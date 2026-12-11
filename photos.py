# Member photos: check an uploaded picture and turn it into a small square
# thumbnail, with Pillow (pip install pillow), Python's image library.
#
#   jpeg_bytes = make_thumbnail(uploaded_file)    # or raises PhotoError
#
# Why redraw every photo instead of saving the upload as it is?
#   - Size: a phone photo is often 3-5 MB; the thumbnail is about 15 KB.
#   - Safety: the file is decoded as a real picture and saved afresh, so
#     whatever else was in it (hidden data, the GPS position where the
#     photo was taken) is left behind. Files that aren't really pictures
#     are refused.

from io import BytesIO

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_UPLOAD_BYTES = 5 * 1024 * 1024        # 5 MB
SIZE = 256                                # the thumbnail is 256 x 256 pixels
# "MPO" is a JPEG with extra pictures inside, as many phones and cameras
# save them; Pillow reads its main picture like any JPEG.
ALLOWED_FORMATS = {"JPEG", "MPO", "PNG", "WEBP", "GIF"}
# A small file can claim to be a gigantic picture (a "decompression bomb")
# that would use up all the memory. Pillow refuses pictures above this.
Image.MAX_IMAGE_PIXELS = 40_000_000       # 40 megapixels, e.g. 8000 x 5000


class PhotoError(Exception):
    """The upload can't be used; the message says why, for the form."""


def make_thumbnail(upload):
    """An uploaded file (from request.files) -> the bytes of a 256 x 256
    JPEG, cropped from the middle of the picture."""
    data = upload.read(MAX_UPLOAD_BYTES + 1)
    if not data:
        raise PhotoError("The photo file was empty.")
    if len(data) > MAX_UPLOAD_BYTES:
        raise PhotoError("Photos can be at most 5 MB.")
    try:
        with Image.open(BytesIO(data)) as picture:
            if picture.format not in ALLOWED_FORMATS:
                raise PhotoError("Please choose a JPEG, PNG, WebP or GIF picture.")
            # For a big JPEG, decode a smaller version straight away: much
            # faster, and uses far less memory.
            picture.draft("RGB", (SIZE * 2, SIZE * 2))
            # Phones save photos sideways with a note saying "turn me";
            # this turns them the right way up.
            picture = ImageOps.exif_transpose(picture)
            if picture.mode in ("RGBA", "LA", "P"):
                # See-through parts (PNG, GIF) become white, as JPEG has
                # no see-through.
                picture = picture.convert("RGBA")
                background = Image.new("RGB", picture.size, "white")
                background.paste(picture, mask=picture.getchannel("A"))
                picture = background
            else:
                picture = picture.convert("RGB")
            # Crop to a square from the middle, then shrink to SIZE x SIZE.
            square = ImageOps.fit(picture, (SIZE, SIZE), Image.Resampling.LANCZOS)
    except PhotoError:
        raise
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError) as problem:
        if isinstance(problem, Image.DecompressionBombError):
            raise PhotoError("That picture is too big (too many pixels).") from problem
        raise PhotoError("That file isn't a picture we can read.") from problem

    out = BytesIO()
    square.save(out, "JPEG", quality=85, optimize=True)
    return out.getvalue()

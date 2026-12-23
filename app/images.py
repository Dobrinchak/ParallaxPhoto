from dotenv import load_dotenv
from imagekitio import ImageKit

load_dotenv()

# The SDK reads IMAGEKIT_PRIVATE_KEY from the environment.
imagekit = ImageKit()

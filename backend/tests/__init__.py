import os
import sys

# Put the backend/ dir on sys.path so tests can `import db`, `import ranker`, etc.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Tests never read the real cv/cv.md (personal data, and different on every
# machine): the ranker gets a fixture CV instead.
import ranker  # noqa: E402

ranker.CV_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "cv_engineer.md")

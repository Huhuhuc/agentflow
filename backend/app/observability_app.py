"""Optional composition entry point that preserves the main app lifespan."""
from .main import app as _app
from .observability import install

# Keep the default entry point untouched; the scale demo opts into instrumentation.
install(_app)
app = _app

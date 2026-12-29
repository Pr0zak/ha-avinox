from homeassistant.components.recorder import Recorder, migration
from homeassistant.helpers import recorder as recorder_helper
import pytest
from sqlalchemy.orm.session import Session

# Home Assistant imports these names for type checkers only, but its test
# fixtures read the annotations, which fails on Python 3.14.
migration.Recorder = Recorder
recorder_helper.Session = Session
recorder_helper.Recorder = Recorder


@pytest.fixture(autouse=True)
def _custom(request):
    """Load the integration from this repo. The recorder, where a test uses it, has to come first."""
    if "recorder_mock" in request.fixturenames:
        request.getfixturevalue("recorder_mock")
    request.getfixturevalue("enable_custom_integrations")

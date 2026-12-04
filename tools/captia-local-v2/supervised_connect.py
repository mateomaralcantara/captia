"""Start CONNECT with its existing workstation arguments."""

import json
import os
import sys

from captia_connect import main


if __name__ == "__main__":
    sys.argv.extend(json.loads(os.environ.pop("CAPTIA_SUPERVISOR_CONNECT_ARGS")))
    main()

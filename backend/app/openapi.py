"""Prints the description of the API, from which the types of the pages are made:

    python -m app.openapi > ../frontend/openapi.json

It needs no database and no secret.
"""

import json

from app.main import new_app

if __name__ == "__main__":
    # Sorted, so that the file changes only when the API does.
    print(json.dumps(new_app().openapi(), indent=2, sort_keys=True))

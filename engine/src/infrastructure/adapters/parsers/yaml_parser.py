import pandas as pd
import yaml

from application.ports.parser import Parser


class YamlParser(Parser):
    """Expects a list of objects:

        - id: 1
          name: a
        - id: 2
          name: b
    """

    def parse(self, content: bytes) -> pd.DataFrame:
        return pd.DataFrame(yaml.safe_load(content))

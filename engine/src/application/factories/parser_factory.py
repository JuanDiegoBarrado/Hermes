from application.ports.parser import Parser


class ParserFactory:
    """Creates the Parser of a format ("csv", "json", "yaml"...).

    The dictionary {format: its Parser class} is given when the application starts.
    """

    def __init__(self, parsers: dict[str, type[Parser]]) -> None:
        self._parsers = parsers

    def create(self, format: str) -> Parser:
        return self._parsers[format]()

from application.ports.serializer import Serializer


class SerializerFactory:
    """Creates the Serializer of a format ("csv", "json", "yaml"...).

    The dictionary {format: its Serializer class} is given when the application starts.
    """

    def __init__(self, serializers: dict[str, type[Serializer]]) -> None:
        self._serializers = serializers

    def create(self, format: str) -> Serializer:
        return self._serializers[format]()

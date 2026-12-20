import boto3

from application.ports.writer import Writer


class S3Writer(Writer):
    """Writes an object to S3. Options: `bucket`, `key`.

    boto3 finds the credentials (environment variables, ~/.aws, a role...).
    """

    def __init__(self, bucket: str, key: str) -> None:
        self._bucket = bucket
        self._key = key

    def write(self, content: bytes) -> None:
        boto3.client("s3").put_object(Bucket=self._bucket, Key=self._key, Body=content)

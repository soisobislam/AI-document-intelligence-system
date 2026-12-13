class DocumentProcessingError(Exception):
    """Base class for errors that make a document impossible to process."""


class UnsupportedFileError(DocumentProcessingError):
    """The file type is not one we accept."""


class CorruptedFileError(DocumentProcessingError):
    """The file claims a supported type but cannot be read."""

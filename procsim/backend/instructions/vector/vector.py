from mypy_extensions import mypyc_attr, trait


@mypyc_attr(allow_interpreted_subclasses=True)
@trait
class Vector:
    """Common base for backend vector instructions and VectorUnit dispatch."""

    vl: int

"""Synthetic saved vectors only; no model, database, corpus or image files."""

from product_search.search.nail_contracts import (
    MODEL_DIMENSIONS,
    CatalogPhoto,
    CatalogProduct,
    PhotoEmbeddings,
)


def photo(n):
    row = lambda dim: (1.0,) + (0.0,) * (dim - 1)
    return PhotoEmbeddings(
        1,
        "a" * 64,
        tuple(range(1, n + 1)),
        tuple((k, tuple(row(dim) for _ in range(n))) for k, dim in MODEL_DIMENSIONS),
    )


def product(pid, n=1):
    return CatalogProduct(pid, (CatalogPhoto(str(pid), photo(n)),))

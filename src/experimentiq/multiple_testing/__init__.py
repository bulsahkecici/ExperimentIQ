"""Multiple-testing corrections."""

from experimentiq.multiple_testing.corrections import (
    benjamini_hochberg,
    bonferroni,
    hierarchical_testing,
    holm,
)

__all__ = ["benjamini_hochberg", "bonferroni", "hierarchical_testing", "holm"]

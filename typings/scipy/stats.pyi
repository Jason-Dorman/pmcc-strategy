# Minimal stubs for pyright strict: only what the ORD research calls (DEC-89's pattern).
import numpy as np
import numpy.typing as npt

class _Norm:
    def ppf(self, q: float) -> float: ...
    def cdf(self, x: float) -> float: ...

norm: _Norm

class SignificanceResult:
    statistic: float
    pvalue: float

def spearmanr(a: npt.ArrayLike, b: npt.ArrayLike) -> SignificanceResult: ...
def skew(a: npt.ArrayLike) -> np.float64: ...
def kurtosis(a: npt.ArrayLike, fisher: bool = True) -> np.float64: ...

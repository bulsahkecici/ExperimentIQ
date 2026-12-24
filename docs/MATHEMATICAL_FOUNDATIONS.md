# Mathematical foundations

## Sample size, binary metric

For absolute MDE $\delta = p_t - p_c$, treatment share $w_t$ and control share $w_c$,

```math
n = (z_{1-\alpha'/2} + z_{1-\beta})^2 \frac{p_c(1-p_c)/w_c + p_t(1-p_t)/w_t}{\delta^2},
```

where $\alpha' = \alpha / (k-1)$ for $k$ arms (Bonferroni across the
treatment-versus-control comparisons) and $\alpha' = \alpha$ for two arms.
One-sided tests replace $\alpha'/2$ with $\alpha'$.

## Welch statistic

```math
t = \frac{\bar Y_t - \bar Y_c}{\sqrt{s_t^2/n_t + s_c^2/n_c}}, \qquad
\nu = \frac{(s_t^2/n_t + s_c^2/n_c)^2}{\frac{(s_t^2/n_t)^2}{n_t-1} + \frac{(s_c^2/n_c)^2}{n_c-1}}.
```

## Non-inferiority and TOST

With $\hat\Delta = \bar Y_t - \bar Y_c$, standard error $s$, margin $m$ and
critical value $c = t_{1-\alpha,\nu}$:

```math
\text{non-inferior} \iff \hat\Delta - c\,s > -m, \qquad
\text{equivalent} \iff -m < \hat\Delta - c\,s \ \text{and}\ \hat\Delta + c\,s < m.
```

The interval $\hat\Delta \pm c s$ has level $1 - 2\alpha$.

## CUPED

```math
\theta = \frac{\mathrm{Cov}(Y,X)}{\mathrm{Var}(X)}, \qquad
Y^{\mathrm{adj}} = Y - \theta(X - \mathbb{E}[X]).
```

Variance reduction is approximately $\rho^2$ when $X$ is pre-treatment.

## Delta method for ratios

For $R = \sum N_i / \sum D_i$ over $n$ units,

```math
\widehat{\mathrm{Var}}(R) = \frac{1}{n\,\bar D^2}\,\widehat{\mathrm{Var}}(N_i - R\,D_i).
```

## Beta-Binomial

Prior $\mathrm{Beta}(a,b)$, data $s$ successes in $n$ trials:

```math
p \mid \text{data} \sim \mathrm{Beta}(a+s, b+n-s).
```

## Lan-DeMets O'Brien-Fleming boundaries

A two-sided symmetric design at overall level $\alpha$ spends $\alpha/2$ on
each side through the Lan-DeMets O'Brien-Fleming function, so the cumulative
two-sided spend at information fraction $t$ is

```math
\alpha(t) = 2\left[2 - 2\Phi\!\left(z_{1-\alpha/4}/\sqrt{t}\right)\right],
\qquad \alpha(1) = \alpha .
```

This matches gsDesign (`sfLDOF`, `test.type = 2`), rpact (`asOF`) and SAS PROC
SEQDESIGN: five equally spaced looks at $\alpha = 0.05$ give 4.877, 3.357,
2.680, 2.290, 2.031.

Let $S_k = Z_k\sqrt{t_k}$ (a Brownian motion observed at $t_1 < \dots < t_K$),
with independent increments $S_k - S_{k-1} \sim N(0, t_k - t_{k-1})$. Let
$f_k$ be the sub-density of $S_k$ on the continuation region
$|S_j| < b_j\sqrt{t_j},\ j \le k$:

```math
f_1(s) = \phi_{t_1}(s), \qquad
f_k(s) = \int_{-b_{k-1}\sqrt{t_{k-1}}}^{\,b_{k-1}\sqrt{t_{k-1}}} f_{k-1}(u)\,\phi_{t_k-t_{k-1}}(s-u)\,du .
```

The boundary $b_k$ solves

```math
\int f_{k-1}(u)\,\Pr\!\left(|u + \varepsilon| \ge b_k\sqrt{t_k}\right) du = \alpha(t_k) - \alpha(t_{k-1}),
\qquad \varepsilon \sim N(0, t_k - t_{k-1}),
```

evaluated with Simpson's rule on an 801-point grid and Brent's method
(Armitage, McPherson and Rowe, 1969; Jennison and Turnbull, 2000). The same
recursion, applied to fixed boundaries, reproduces the classical Pocock (1977)
and O'Brien-Fleming (1979) constants at overall $\alpha = 0.05$
(`boundary_crossing_probability`, tested in `tests/test_regressions.py`).

## SRM

Chi-square goodness of fit of observed assignment counts against the planned
ratios. Planned arms with no units are kept with a count of zero.

## AIPW

```math
\hat\tau = n^{-1}\sum_i \Big[\hat\mu_1(X_i)-\hat\mu_0(X_i) + \frac{W_i(Y_i-\hat\mu_1(X_i))}{\hat e(X_i)} - \frac{(1-W_i)(Y_i-\hat\mu_0(X_i))}{1-\hat e(X_i)}\Big].
```

## References

- Deng, Xu, Kohavi, Walker. Improving the Sensitivity of Online Controlled Experiments by Utilizing Pre-Experiment Data. WSDM 2013. DOI: 10.1145/2433396.2433413
- Kohavi, Tang, Xu. *Trustworthy Online Controlled Experiments*. Cambridge University Press, 2020.
- O'Brien, Fleming. A multiple testing procedure for clinical trials. *Biometrics*, 1979.
- Lan, DeMets. Discrete sequential boundaries for clinical trials. *Biometrika*, 1983.
- Pocock. Group sequential methods in the design and analysis of clinical trials. *Biometrika*, 1977.
- Jennison, Turnbull. *Group Sequential Methods with Applications to Clinical Trials*. Chapman & Hall/CRC, 2000.
- Holm. A simple sequentially rejective multiple test procedure. *Scandinavian Journal of Statistics*, 1979.
- Benjamini, Hochberg. Controlling the false discovery rate. *JRSS-B*, 1995.
- Fabijan et al. Diagnosing Sample Ratio Mismatch in Online Controlled Experiments. KDD 2019.
- Künzel, Sekhon, Bickel, Yu. Metalearners for estimating heterogeneous treatment effects using machine learning. *PNAS*, 2019.

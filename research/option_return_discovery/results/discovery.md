# Discovery: executable unit returns on development data (2018-2022)

Every standard structure priced at every decision with SPEC §4's execution (next session's
close, buy at the ask, sell at the bid, fees, liquidation marks). `mean_ror` is net P&L per
dollar of maximum loss; `t_dates` is the t-statistic across decision dates (trades on one date
are not independent; weekly 30-day trades also overlap, so SPX and ETF t-statistics overstate
by about 2×). Sorts: quintiles within each date (cross-section) or terciles of the feature's
pooled values (one-name panels), with the top-minus-bottom t-statistic.

## spx

| shape | trades | dates | mean_ror | median_ror | win | t_dates | mean_pnl |
|---|---|---|---|---|---|---|---|
| cal_m1_m2 | 221 | 221 | -0.148 | -0.193 | 0.367 | -4.238 | -406.712 |
| cal_put_m1_m2 | 221 | 221 | -0.163 | -0.174 | 0.389 | -4.033 | -424.994 |
| cal_w2_m1 | 259 | 259 | -0.049 | -0.026 | 0.486 | -1.935 | -90.710 |
| m1_long_call_spread | 257 | 257 | 0.156 | 0.457 | 0.541 | 2.488 | 592.810 |
| m1_long_put_spread | 257 | 257 | 0.031 | -0.999 | 0.280 | 0.282 | -23.135 |
| m1_long_straddle | 257 | 257 | 0.065 | -0.072 | 0.440 | 1.050 | 281.732 |
| m1_short_condor | 257 | 257 | -0.094 | -0.052 | 0.463 | -2.999 | -793.738 |
| m1_short_fly | 257 | 257 | -0.209 | -0.391 | 0.362 | -4.668 | -1343.473 |
| m1_short_put_spread | 257 | 257 | 0.009 | 0.115 | 0.805 | 0.416 | -21.968 |
| w2_long_straddle | 260 | 260 | 0.021 | -0.101 | 0.419 | 0.379 | -145.962 |
| w2_short_condor | 260 | 260 | -0.042 | 0.031 | 0.527 | -1.449 | -324.096 |
| w2_short_fly | 260 | 260 | -0.125 | -0.269 | 0.404 | -2.329 | -524.981 |
| w2_short_put_spread | 260 | 260 | 0.004 | 0.077 | 0.827 | 0.177 | -8.331 |

Best single-feature buckets (spx, top 12 by the better end):

| shape | feature | bottom | top | t_top_minus_bottom | best_bucket |
|---|---|---|---|---|---|
| m1_long_put_spread | iv | 0.337 | -0.231 | nan | 0.337 |
| m1_long_put_spread | dd252 | -0.198 | 0.313 | nan | 0.313 |
| m1_long_call_spread | vix_term | -0.012 | 0.278 | nan | 0.278 |
| m1_long_put_spread | skew | 0.266 | -0.174 | nan | 0.266 |
| m1_long_straddle | iv_rv | 0.240 | 0.043 | nan | 0.240 |
| m1_long_straddle | vrp | 0.234 | -0.028 | nan | 0.234 |
| m1_long_call_spread | skew | 0.096 | 0.231 | nan | 0.231 |
| m1_long_call_spread | iv_rv | 0.223 | 0.190 | nan | 0.223 |
| m1_long_straddle | iv | 0.218 | -0.014 | nan | 0.218 |
| m1_long_call_spread | dd252 | 0.205 | 0.029 | nan | 0.205 |
| m1_long_call_spread | iv | 0.080 | 0.203 | nan | 0.203 |
| m1_long_put_spread | straddle_spread | 0.198 | 0.121 | nan | 0.198 |

## etf

| shape | trades | dates | mean_ror | median_ror | win | t_dates | mean_pnl |
|---|---|---|---|---|---|---|---|
| cal_m1_m2 | 1643 | 239 | -0.310 | -0.321 | 0.310 | -13.975 | -35.337 |
| cal_straddle_m1_m2 | 1647 | 241 | -0.330 | -0.319 | 0.309 | -13.687 | -71.726 |
| m1_long_call | 1935 | 257 | -0.031 | -0.619 | 0.373 | -0.442 | 5.794 |
| m1_long_put | 1937 | 257 | -0.047 | -0.933 | 0.273 | -0.497 | -47.857 |
| m1_long_straddle | 1934 | 257 | -0.035 | -0.224 | 0.369 | -0.866 | -42.059 |
| m1_short_call_spread | 1641 | 257 | -0.133 | 0.040 | 0.509 | -4.858 | -49.191 |
| m1_short_fly | 1489 | 259 | -0.186 | -0.150 | 0.399 | -8.458 | -61.721 |
| m1_short_put_spread | 1701 | 259 | -0.071 | 0.172 | 0.624 | -2.831 | -29.972 |

Best single-feature buckets (etf, top 12 by the better end):

| shape | feature | bottom | top | t_top_minus_bottom | best_bucket |
|---|---|---|---|---|---|
| m1_long_call | straddle_spread | 0.144 | -0.171 | -4.189 | 0.144 |
| m1_long_call | skew | 0.082 | 0.010 | -0.707 | 0.082 |
| m1_long_call | dd252 | -0.073 | 0.070 | 1.945 | 0.070 |
| m1_long_call | put_skew | 0.005 | 0.040 | 0.357 | 0.040 |
| m1_long_call | iv | 0.034 | -0.071 | -1.060 | 0.034 |
| m1_long_call | mom21 | -0.075 | 0.025 | 1.197 | 0.025 |
| m1_long_straddle | straddle_spread | 0.019 | -0.096 | -2.665 | 0.019 |
| m1_long_straddle | iv | 0.012 | -0.063 | -1.618 | 0.012 |
| m1_long_call | term | 0.011 | -0.039 | -0.690 | 0.011 |
| m1_long_put | vix_term | -0.149 | 0.009 | 1.755 | 0.009 |
| m1_long_straddle | put_skew | -0.062 | 0.008 | 1.365 | 0.008 |
| m1_long_call | iv_over_rv | -0.055 | 0.007 | 0.670 | 0.007 |

## stocks

| shape | trades | dates | mean_ror | median_ror | win | t_dates | mean_pnl |
|---|---|---|---|---|---|---|---|
| cal_m1_m2 | 4858 | 59 | -0.331 | -0.331 | 0.319 | -11.510 | -92.278 |
| cal_straddle_m1_m2 | 4856 | 59 | -0.322 | -0.311 | 0.327 | -9.052 | -172.314 |
| m1_long_call | 5287 | 59 | 0.006 | -0.578 | 0.374 | 0.074 | 2.488 |
| m1_long_put | 5289 | 59 | -0.196 | -0.939 | 0.261 | -1.686 | -104.403 |
| m1_long_straddle | 5286 | 59 | -0.059 | -0.254 | 0.367 | -1.093 | -102.044 |
| m1_short_call_spread | 4947 | 59 | -0.207 | 0.000 | 0.499 | -4.281 | -126.344 |
| m1_short_fly | 4704 | 59 | -0.372 | -0.336 | 0.349 | -8.761 | -177.410 |
| m1_short_put_spread | 5002 | 59 | -0.093 | 0.183 | 0.618 | -1.820 | -51.455 |

Best single-feature buckets (stocks, top 12 by the better end):

| shape | feature | bottom | top | t_top_minus_bottom | best_bucket |
|---|---|---|---|---|---|
| m1_long_call | earn_in | -0.040 | 0.063 | 1.477 | 0.063 |
| m1_long_call | iv | 0.041 | 0.059 | 0.150 | 0.059 |
| m1_long_call | mom21 | -0.050 | 0.057 | 1.171 | 0.057 |
| m1_long_call | put_skew | -0.031 | 0.044 | 1.112 | 0.044 |
| m1_long_call | iv_over_rv | 0.041 | -0.084 | -1.654 | 0.041 |
| m1_long_call | dd252 | 0.036 | -0.003 | -0.355 | 0.036 |
| m1_long_call | term | 0.021 | -0.041 | -0.934 | 0.021 |
| m1_long_call | iv_rv | 0.013 | -0.050 | -0.912 | 0.013 |
| m1_long_call | skew | -0.069 | 0.007 | 1.347 | 0.007 |
| m1_long_call | straddle_spread | 0.005 | -0.058 | -0.987 | 0.005 |
| m1_long_call | vix_term | -0.009 | -0.021 | -0.261 | -0.009 |
| m1_long_call | vrp_var | -0.017 | -0.025 | -0.117 | -0.017 |

## events

| shape | trades | dates | mean_ror | median_ror | win | t_dates | mean_pnl |
|---|---|---|---|---|---|---|---|
| across_long_straddle | 1190 | 376 | -0.112 | -0.248 | 0.332 | -4.602 | -107.760 |
| across_short_condor | 585 | 284 | -0.091 | 0.014 | 0.537 | -5.193 | -121.940 |
| across_short_fly10 | 764 | 325 | -0.138 | -0.073 | 0.428 | -6.690 | -163.139 |
| across_short_fly6 | 988 | 353 | -0.294 | -0.224 | 0.346 | -10.443 | -182.884 |
| pre_long_straddle | 1650 | 516 | -0.093 | -0.115 | 0.256 | -9.267 | -97.225 |

Best single-feature buckets (events, top 12 by the better end):

| shape | feature | bottom | top | t_top_minus_bottom | best_bucket |
|---|---|---|---|---|---|
| across_short_condor | event_spread | -0.031 | -0.149 | nan | -0.031 |
| pre_long_straddle | event_spread | -0.039 | -0.176 | nan | -0.039 |
| across_short_condor | iv | -0.039 | -0.146 | nan | -0.039 |
| across_short_fly10 | event_spread | -0.051 | -0.225 | nan | -0.051 |
| across_long_straddle | implied_over_hist | -0.063 | -0.145 | nan | -0.063 |
| pre_long_straddle | implied_over_hist | -0.085 | -0.113 | nan | -0.085 |
| pre_long_straddle | iv | -0.100 | -0.087 | nan | -0.087 |
| across_short_condor | implied_over_hist | -0.099 | -0.099 | nan | -0.099 |
| across_short_fly10 | iv | -0.104 | -0.189 | nan | -0.104 |
| across_long_straddle | event_spread | -0.107 | -0.162 | nan | -0.107 |
| across_long_straddle | iv | -0.129 | -0.110 | nan | -0.110 |
| across_short_fly10 | implied_over_hist | -0.143 | -0.157 | nan | -0.143 |

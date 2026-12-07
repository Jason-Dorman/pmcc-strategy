# Friction: development unit returns at the quotes and at the mid (2018-2022)

`ror_quotes` is SPEC §4's net return on maximum loss (buy at the ask, sell at the bid, fees);
`ror_mid` re-prices the same units at the mid without fees; `friction` is the difference.
Each is the return on that pricing's own maximum loss; the two are compared unit by unit,
over the units where both are defined. `undefined_at_mid` counts the units left out: at
the mid, without fees, their maximum loss is nil or less (a credit as wide as the spread,
a calendar with no net debit), so no return on risk exists.

## spx

| shape | trades | undefined_at_mid | ror_quotes | ror_mid | friction |
|---|---|---|---|---|---|
| cal_m1_m2 | 221 | 0 | -0.148 | -0.041 | 0.107 |
| cal_put_m1_m2 | 221 | 0 | -0.163 | -0.033 | 0.130 |
| cal_w2_m1 | 259 | 0 | -0.049 | 0.050 | 0.099 |
| m1_long_call_spread | 257 | 0 | 0.156 | 0.184 | 0.028 |
| m1_long_put_spread | 257 | 0 | 0.031 | 0.054 | 0.023 |
| m1_long_straddle | 257 | 0 | 0.065 | 0.075 | 0.010 |
| m1_short_condor | 257 | 0 | -0.094 | -0.075 | 0.018 |
| m1_short_fly | 257 | 0 | -0.209 | -0.184 | 0.024 |
| m1_short_put_spread | 257 | 0 | 0.009 | 0.016 | 0.007 |
| w2_long_straddle | 260 | 0 | 0.021 | 0.035 | 0.014 |
| w2_short_condor | 260 | 0 | -0.042 | -0.023 | 0.019 |
| w2_short_fly | 260 | 0 | -0.125 | -0.088 | 0.037 |
| w2_short_put_spread | 260 | 0 | 0.004 | 0.010 | 0.007 |

## etf

| shape | trades | undefined_at_mid | ror_quotes | ror_mid | friction |
|---|---|---|---|---|---|
| cal_m1_m2 | 1640 | 3 | -0.309 | -0.015 | 0.293 |
| cal_straddle_m1_m2 | 1644 | 3 | -0.329 | -0.016 | 0.313 |
| m1_long_call | 1935 | 0 | -0.031 | 0.038 | 0.069 |
| m1_long_put | 1937 | 0 | -0.047 | 0.049 | 0.096 |
| m1_long_straddle | 1934 | 0 | -0.035 | 0.046 | 0.081 |
| m1_short_call_spread | 1640 | 1 | -0.133 | -0.072 | 0.061 |
| m1_short_fly | 1486 | 3 | -0.184 | -0.024 | 0.160 |
| m1_short_put_spread | 1701 | 0 | -0.071 | 0.003 | 0.074 |

## stocks

| shape | trades | undefined_at_mid | ror_quotes | ror_mid | friction |
|---|---|---|---|---|---|
| cal_m1_m2 | 4853 | 5 | -0.331 | 0.044 | 0.375 |
| cal_straddle_m1_m2 | 4852 | 4 | -0.321 | 0.051 | 0.372 |
| m1_long_call | 5287 | 0 | 0.006 | 0.098 | 0.092 |
| m1_long_put | 5289 | 0 | -0.196 | -0.122 | 0.074 |
| m1_long_straddle | 5286 | 0 | -0.059 | 0.027 | 0.086 |
| m1_short_call_spread | 4945 | 2 | -0.206 | -0.083 | 0.123 |
| m1_short_fly | 4688 | 16 | -0.368 | -0.004 | 0.365 |
| m1_short_put_spread | 5001 | 1 | -0.093 | 0.039 | 0.132 |

## events

| shape | trades | undefined_at_mid | ror_quotes | ror_mid | friction |
|---|---|---|---|---|---|
| across_long_straddle | 1190 | 0 | -0.112 | -0.000 | 0.112 |
| across_short_condor | 585 | 0 | -0.091 | 0.026 | 0.117 |
| across_short_fly10 | 764 | 0 | -0.138 | 0.006 | 0.143 |
| across_short_fly6 | 988 | 0 | -0.294 | -0.021 | 0.273 |
| pre_long_straddle | 1650 | 0 | -0.093 | 0.017 | 0.111 |

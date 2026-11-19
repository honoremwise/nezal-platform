"""United States federal payroll rules for 2026, as published (checked November 2026):

- Federal income tax withholding: IRS Publication 15-T (2026), Worksheet 1A and the Annual
  Percentage Method tables for automated payroll systems (Form W-4 2020 or later).
- Social Security 6.2% employee + 6.2% employer up to a $184,500 wage base; Medicare 1.45% + 1.45%
  with no cap; Additional Medicare 0.9% withheld from the employee on wages over $200,000 (SSA, IRS).
- FUTA 6.0% less the 5.4% state credit = 0.6% on the first $7,000 per employee per year.

Brackets are [annual adjusted wage over, rate]; the tentative amount is worked out from them.
"""

US_2026 = {
    "ss_rate": "0.062", "ss_wage_base": 184500,
    "medicare_rate": "0.0145", "addl_medicare_rate": "0.009", "addl_medicare_threshold": 200000,
    "futa_rate": "0.006", "futa_wage_base": 7000,
    "line_1g": {"married": 12900, "other": 8600},
    "brackets": {
        "standard": {
            "married": [[0, "0"], [19300, "0.10"], [44100, "0.12"], [120100, "0.22"], [230700, "0.24"],
                        [422850, "0.32"], [531750, "0.35"], [788000, "0.37"]],
            "single": [[0, "0"], [7500, "0.10"], [19900, "0.12"], [57900, "0.22"], [113200, "0.24"],
                       [209275, "0.32"], [263725, "0.35"], [648100, "0.37"]],
            "head": [[0, "0"], [15550, "0.10"], [33250, "0.12"], [83000, "0.22"], [121250, "0.24"],
                     [217300, "0.32"], [271750, "0.35"], [656150, "0.37"]],
        },
        "step2": {
            "married": [[0, "0"], [16100, "0.10"], [28500, "0.12"], [66500, "0.22"], [121800, "0.24"],
                        [217875, "0.32"], [272325, "0.35"], [400450, "0.37"]],
            "single": [[0, "0"], [8050, "0.10"], [14250, "0.12"], [33250, "0.22"], [60900, "0.24"],
                       [108938, "0.32"], [136163, "0.35"], [328350, "0.37"]],
            "head": [[0, "0"], [12075, "0.10"], [20925, "0.12"], [45800, "0.22"], [64925, "0.24"],
                     [112950, "0.32"], [140175, "0.35"], [332375, "0.37"]],
        },
    },
}
NOTE_2026 = "IRS Pub 15-T (2026) annual percentage method; SSA 2026 wage base; FUTA 0.6% on $7,000."

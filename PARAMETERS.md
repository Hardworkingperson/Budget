# Parameter sources, interpretation and limits

This document explains the supplied case assumptions and implementation choices. It does not add empirical calibration or an unperformed sensitivity experiment.

| Group | Baseline | Source or choice | Planning interpretation and limitation |
|---|---|---|---|
| Horizon | 5 annual steps | Competition planning scenario | A strategic endpoint projection, not a longitudinal forecast validated against observations. |
| Mortality and new entries | d=0.05, g=0.07 | Supplied demographic scenario | The survival transition applies mortality once; entries equal 7% of the current elderly population and enter self-care. These are case assumptions rather than estimated local rates. |
| Functional decline | p=0.045, q=0.10 | Input transition sheet | Common conditional transitions across communities, with no recovery or direct self-care-to-disability transition. This simplifies heterogeneity. |
| Monthly spending ratios | 0.20, 0.25, 0.30 | Service workbook expenditure-ceiling sheet | Greater dependence is allowed a greater income share in the case. These ceilings are not observed expenditure shares or fitted price elasticities. |
| Demand scaling | min(1, ceiling / theoretical paid-bundle expenditure) | Explicit modelling rule | Retains the supplied paid-service mix while enforcing the ceiling. It does not choose clinical priorities or eliminate unmet needs. Free emergency support is not scaled. |
| Daily conversion | Monthly demand / 30 | Common time-unit convention | Represents average daily instances, not peak-day workload. Continuous demand is used; rounded columns are reporting outputs. |
| Construction costs | CNY 180k, 320k, 450k | Station cost workbook | Discrete investment options. These are not current market quotations. |
| Capacity | 1,000, 2,000, 3,000 instances/day | Station cost/capacity workbook | Raw aggregate daily service instances enforce hard capacity. Different service types do not have separate staffing or time requirements in this model. |
| Budget | CNY 1.2 million | Competition baseline | Limits construction expenditure, distinct from resident affordability. |
| Radius | 1,000 m | Competition baseline | A spatial eligibility cutoff. It does not certify an older resident's walking ability, actual road distance or universal planning compliance. |
| Distance scores | 1.00, 0.90, 0.75, 0.60 at [0,300], (300,500], (500,650], (650,1000] m | Satisfaction workbook | Decreasing bands represent a greater travel burden. Stepwise case rules avoid unsupported fine-scale interpolation. Score spacing is supplied rather than empirically estimated. |
| Response scores | 1.00, 0.93, 0.85, 0.72, 0.60 | Satisfaction workbook | Progressively lower response as effective utilization crosses 0.60, 0.75, 0.85 and 0.95. This is a service-pressure proxy, not an observed waiting-time or queueing model. |
| Effective utilization | sum(Q_i * S_ij) / installed capacity | Implemented score-dependent load | Distinct from raw utilization sum(Q_i)/capacity. A station can have high raw load and a lower effective utilization; both are reported for the joint solution. |
| Operational weights | Distance 0.4, response 0.6 | Normalize supplied 0.2 and 0.3 after omitting price | Preserves their relative importance while holding reference prices fixed. Omitting the price component is a simplification, not equivalence to price-inclusive satisfaction. |
| Coverage weight | 10 | Explicit baseline preference | A 0.01 increase in coverage adds 0.10 to Z, equal to a 0.10 increase in effective satisfaction. It is a compensatory trade-off, not strict lexicographic priority. |
| Lower-open interval guard | 1e-6 | Numerical modelling choice shared across methods | Defines the guarded response model whose optimality is certified. It is not an empirical response threshold or a statement about exact-real open inequalities. |
| Local moves and improvement | At most 30 accepted allocation moves; gain >1e-10 | Algorithm configuration | Stops unproductive or lengthy local search while retaining feasible consistent states. Hitting the cap does not prove a local optimum. |

For example, a community 500 m from its station has distance score 0.90. If its station's consistent response is 0.85, the operational score is `0.4*0.90 + 0.6*0.85 = 0.87`. This is an implication of the specified score, not a claim that 87% of residents would report satisfaction.

For a fixed membership, response consistency is tested at all five possible levels using `u(r)=A+B*r`. A membership lacking a consistent level is rejected. The joint MILP and allocation policy use the same numerical interval guard. Effective utilization describes the case's scoring mechanism; it should not be interpreted as staff occupancy or an empirically validated mechanism by which satisfaction changes demand.

## Algorithm parameters

BP-GA and penalty GA use population 60, 80 generations, 0.85 single-point crossover, 0.10 per-coordinate random reset, three-person tournaments and four elites. Their starting populations and duplicate/refill rules are controlled so that the comparison focuses on offspring budget handling. These values specify a reproducible configuration, not a calibrated optimum. Reset can leave a coordinate unchanged.

NSGA-II uses population 80, 100 generations, 0.90 two-point crossover and 0.12 per-coordinate reset. Its selection objectives are coverage and effective satisfaction. Greedy construction search uses six restarts and a maximum of 200 improving steps per restart. Distinct search budgets are disclosed; the results are not an equal-computation ranking.

## Related work and the paper's distinction

The paper does not claim that forecasting, affordability and siting have never been integrated. Lee and Jeong (2025), DOI [10.1038/s41598-025-90096-y](https://doi.org/10.1038/s41598-025-90096-y), address senior-center location and travel distance with a genetic algorithm. Yu, Liu and Cai (2026), DOI [10.3390/engproc2026159014](https://doi.org/10.3390/engproc2026159014), integrate functional-state forecasts, consumption-adjusted demand, station optimization, pricing and sensitivity analysis in a competition-derived case.

This implementation focuses on explicit discrete response consistency, direct joint location–allocation optimization, and separation of a construction-policy enumeration reference from the joint optimum. BP-GA is an evaluated budget-repair configuration, not a claim to a new general-purpose genetic operator. The present metrics and assignment rules differ from other studies; their numerical outcomes should not be treated as an apples-to-apples ranking.

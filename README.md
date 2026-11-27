# Budget: community elderly-care location and allocation

Reproducibility materials for **Demand-Driven Multi-Scale Capacitated Facility Location for Community Elderly-Care Services under Budget Constraints** (ICORES 2027).

The case is **Problem B of the 2026 Chinese Society for Electrical Engineering Cup undergraduate mathematical modelling competition**, concerning the construction and optimization of embedded community elderly-care service stations. It is a competition planning dataset. No service-provider collaboration, field implementation, or independent real-world validation is reported.

The repository combines the five released input workbooks with a single-file Python implementation, the completed baseline experiment, and methodological documentation.

## Inputs

| Workbook in this repository | Content |
|---|---|
| `community_basic_data.xlsx` | Community populations, functional states, incomes and demographic parameters |
| `service_demand_data.xlsx` | Six service categories, frequencies, reference prices and expenditure ceilings |
| `station_construction_and_operation_cost.xlsx` | Three station scales, construction costs, daily capacities and operating costs |
| `inter_community_distance_matrix.xlsx` | Distances between communities A–J |
| `satisfaction_scoring_rules.xlsx` | Supplied satisfaction scoring rules |

The five files are byte-identical to the inputs used for the reported experiment, although the local experiment used Chinese filenames. SHA-256 hashes and the filename correspondence are recorded in `reproducibility/input_hashes.json`. The public script recognizes both naming conventions. Competition source: [official problem-release notice](https://shumo.neepu.edu.cn/info/1004/2131.htm).

## Run in an existing Python environment

Keep `EI_V8_ICORES_single.py` alongside the five workbooks. It can be run directly in PyCharm using an existing interpreter. It does not create an environment or install packages.

```bash
# Small end-to-end check; writes a new timestamped result directory.
python EI_V8_ICORES_single.py --mode quick

# Reported baseline protocol: 30 runs per heuristic, two NSGA-II objectives,
# full budget-feasible construction enumeration and joint MILP.
python EI_V8_ICORES_single.py --mode full --runs 30 --seed 2026 --nsga-objectives 2 --solver-backend scipy --solver-seconds 300 --mip-gap 0

# Joint model only.
python EI_V8_ICORES_single.py --mode joint --solver-backend scipy
```

For inputs elsewhere, append `--inputs "path/to/workbooks"`. For an explicit destination, append `--output "path/to/new_results"`; that destination must not already exist. Without `--output`, each run creates a new directory below `ICORES_results/`. Direct PyCharm execution defaults to `RUN_MODE = "full"` and `REPEATS = 30`; these settings are near the top of the file. Use `--no-plots` when figures are unnecessary.

The tested environment was Python 3.11.5 with NumPy 2.4.6, pandas 2.2.2, openpyxl 3.1.5, SciPy 1.16.1, matplotlib 3.10.0 and PuLP 3.3.1. The baseline joint certificate comes from SciPy/HiGHS. The script can fall back to an existing PuLP/CBC installation, but reproducing the published solver result should use `--solver-backend scipy`. If no supported solver exists, the script reports the missing certificate instead of inventing an optimum. `requirements.txt` records tested versions for users who need them; installation is not required when the existing environment already supplies these packages.

## Model and interpretation

1. A five-year population projection separates self-care, partial-disability and disability states, mortality, functional decline and newly ageing entries.
2. Reference-price expenditure is compared with income-based monthly ceilings. Paid-service frequencies are scaled proportionally when the ceiling binds; free emergency support remains unscaled. Continuous adjusted demand is used for optimization.
3. Construction selects no station or a small, medium or large station at each candidate site. Communities are assigned as whole units within 1,000 m, subject to raw daily-demand capacity and a CNY 1.2 million construction budget.
4. Operational satisfaction is `0.4 * distance_score + 0.6 * response_score`. Response depends on satisfaction-weighted effective utilization. Raw demand, rather than effective demand, enforces capacity. These are different quantities.
5. The reporting objective is `Z = 10 * population_coverage + effective_demand_weighted_satisfaction`. Unserved demand remains in the satisfaction denominator. Profit is descriptive, and is not optimized in the reported scalar model or two-objective NSGA-II.

See [PARAMETERS.md](PARAMETERS.md) for the source, practical interpretation and limits of each parameter group. The supplied scoring bands are planning assumptions; they are not empirically measured satisfaction probabilities, waiting times or universal service standards.

## Methods and two different benchmarks

- **Joint MILP** jointly selects station sites, scales, response levels and community assignments. It retains the solver's own assignments and validates the extracted solution. The lower-open response intervals use a shared numerical guard of `1e-6`; the certificate applies to that guarded model under solver tolerances.
- **PolicyEnum** enumerates all budget-feasible construction vectors, including the empty vector, using the deterministic response-consistent allocation policy. It is an exact construction benchmark under that policy, not the global optimum of the joint location–allocation problem.
- **BP-GA** uses budget repair by random open-station deletion after variation.
- **Penalty GA** uses the same principal GA operators and exactly the same initial population per paired run, but handles over-budget offspring with a penalty rather than offspring repair.
- **NSGA-II** optimizes coverage and effective satisfaction as two objectives. Its reported scalar value is the best `Z` among all feasible candidates evaluated in the run.
- **Greedy-LS** uses six construction-search restarts and strict single-site improvements.

The common allocation policy tests the five response levels for each prospective membership, inserts communities deterministically, and then accepts improving whole-community moves and pair swaps. Each accepted state is response-consistent. It stops on no improvement or after 30 accepted moves; reaching the move cap does not prove local optimality. This replaces an earlier capped allocation–response iteration. Results from that earlier procedure are not reused.

## Completed baseline experiment

The archived results come from **26 November 2026**. There are 30 valid runs per heuristic, 120 in total. The public release adds recognition of the five English workbook filenames; it does not change the experimental algorithm. `reproducibility/source_provenance.json` and `input_filename_aliases.patch` document this difference from the exact experiment source.

| Method | Mean Z | Sample SD | PolicyEnum hits | Mean time (s) |
|---|---:|---:|---:|---:|
| BP-GA | 8.985358 | 0.000122 | 27/30 | 11.27 |
| Penalty GA | 8.983119 | 0.004055 | 15/30 | 8.37 |
| NSGA-II, two objectives | 8.985398 | <1e-12 | 30/30 | 13.28 |
| Greedy-LS | 8.967353 | 0.006038 | 1/30 | 0.56 |

The joint MILP reached `Z = 9.000373128471027` with reported relative gap zero in **30.13 s**, using 1,260 binary variables and 1,551 constraints. It opens medium stations at C and I and a large station at J, costs CNY 1.09 million, and covers 6,307 of 7,579 residents (83.2168%). PolicyEnum evaluated all 15,208 budget-feasible construction plans in **99.46 s**, reaching `Z = 8.985397739496598`.

All four heuristics reach PolicyEnum at least once, but none reaches the joint optimum. The policy reference is **0.1663863%** below the joint optimum, using `100 * (joint_Z - Z) / joint_Z`. A policy-reference hit uses absolute objective tolerance `1e-6`. BP-GA is more stable than the specified penalty GA; NSGA-II attains the policy reference more reliably. The configurations have different population sizes and generation counts, so this is not an equal-effort or universal superiority claim.

The 95% mean intervals in `summary.csv` use Student's t distribution with 29 degrees of freedom. No statistical-significance test is claimed. GA generation traces contain best-so-far feasible objectives. Plan counts include rejected over-budget vectors, whereas allocation-evaluation counts exclude them. Timings are elapsed times on the recorded machine, not guaranteed runtimes on other hardware.

## Reproduction records

`results/baseline_20261126/` includes aggregate statistics, individual runs, trajectories, solver diagnostics, benchmark assignments and enumeration ties. `reproducibility/environment.json` records versions and the configuration without private local paths. For run index `r = 0,...,29`, common GA initial seed is `22026+r`; BP-GA and penalty-GA operator seeds are `22026+r` and `42026+r`; NSGA-II and Greedy-LS operator seeds are `12026+r` and `32026+r`. NSGA-II uses initial seed `22026+r` with population 80, whereas the GAs use 60. Only the two GAs are claimed to have identical initial populations.

Run `python verify_release.py` to check input/source hashes, archived summary statistics, reference-hit counts, paired GA initial-population hashes and exported benchmark objectives. This checks the release and archived evidence; it does not rerun optimization.

The optional `--mode sensitivity` implementation is provided for future analyses. **The manuscript's completed experiment is baseline only**; the release does not claim that revised-model sensitivity, large-scale scalability or field validation has been completed. Current subset precomputation is exponential in community count and is limited to at most 16 communities by the implementation.

## 中文快速说明

本仓库是2026年电工杯B题的论文复现实验材料。保留五个英文名Excel附件，把单文件代码放在同一目录，在PyCharm原环境直接运行即可；默认正式运行，快速检查可将顶部 `RUN_MODE` 改为 `"quick"`。本次正式结果是四种算法各30次，另有联合MILP及建设方案枚举。枚举分配规则基准不等于联合全局最优，不能把BP-GA的27/30写成“27次得到联合全局最优”。参数来源和实际含义见 `PARAMETERS.md`，结果见 `results/baseline_20261126`。

## Full visualizations, without rerunning the experiment

The optimization script's default `MAKE_PLOTS = True` retains its original `algorithm_summary.pdf/png` and `search_trajectories.pdf/png` outputs. The complete figure set is now also archived in [figures](figures), including a [14-page figure catalogue](figures/All_current_figures.pdf). The two original run outputs are preserved in `figures/original_run_outputs/`.

Run the additional Python script to rebuild all 14 figures from completed records:

```bash
python plot_paper_figures.py
# Or select your existing completed experiment and original data directory:
python plot_paper_figures.py --results "path/to/completed_run" --inputs "path/to/workbooks" --output "path/to/figure_exports"
```

This uses existing NumPy, pandas, openpyxl and matplotlib, without installing packages or rerunning optimization. Outputs include editable SVGs, vector PDFs, PNG previews, source-data CSVs and `All_current_figures.pdf`. The workbook `results/baseline_20261126/forecast_inputs.xlsx` provides the exact archived demand projection for plotting.

The set includes the updated two-stage workflow, population projection, demand adjustment, algorithm objective/intervals, runtime, allocation effort, 30-run distributions, search trajectories, budget rejection, station loads, assignments, a schematic network and community demand. The workflow retains the original input/forecasting/search structure but replaces obsolete fixed-point and globally optimal heuristic labels. The network uses abstract circular node positions, not inferred geographic coordinates. Old evaluator sensitivity plots are not relabelled as current experiments; unavailable generation-level rejection traces are not fabricated.

中文：**原来的绘图功能没有删除**。主程序默认仍生成两张基础比较图；新增 `plot_paper_figures.py` 可以对已经跑完的结果一次导出14张完整图，不需要重跑30次实验。原始运行图也已归档。人口图和需求图按本次归档数据恢复，旧模型敏感性图未混入当前结果。

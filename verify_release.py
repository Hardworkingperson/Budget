"""Verify public inputs, source provenance and the archived baseline evidence.

This does not rerun optimization. Requires the same NumPy/pandas/SciPy
environment used for the experiment.
"""
from pathlib import Path
import hashlib,json
import numpy as np
import pandas as pd
from scipy.stats import t

ROOT=Path(__file__).resolve().parent
E=ROOT/'results/baseline_20261126'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()

def main():
 for row in json.loads((ROOT/'reproducibility/input_hashes.json').read_text(encoding='utf-8')):
  assert sha(ROOT/row['public_filename'])==row['sha256'],row['public_filename']
 provenance=json.loads((ROOT/'reproducibility/source_provenance.json').read_text(encoding='utf-8'))
 assert sha(ROOT/'EI_V8_ICORES_single.py')==provenance['public_source_sha256']
 assert json.loads((E/'completion.json').read_text(encoding='utf-8'))['completed']
 r=pd.read_csv(E/'runs.csv');s=pd.read_csv(E/'summary.csv')
 assert len(r)==120 and r.valid.all()
 assert np.allclose(10*r.coverage+r.satisfaction,r.objective,atol=1e-12,rtol=0)
 hits={}
 for _,row in s.iterrows():
  g=r[r.algorithm==row.algorithm];assert len(g)==30
  mean=g.objective.mean();sd=g.objective.std(ddof=1)
  assert abs(mean-row.mean_Z)<1e-12 and abs(sd-row.sd_Z)<1e-12
  ci=t.ppf(.975,29)*sd/np.sqrt(30)
  assert abs((mean-ci)-row.CI95_low)<1e-12
  assert abs((mean+ci)-row.CI95_high)<1e-12
  n=int((np.abs(g.objective-row.reference_Z)<=1e-6).sum())
  assert abs(n/30-row.reference_attainment_rate)<1e-12
  hits[row.algorithm]=n
 bp=r[r.algorithm=='BP-GA'].reset_index(drop=True)
 ga=r[r.algorithm=='Traditional-GA'].reset_index(drop=True)
 assert (bp.initial_population_sha256==ga.initial_population_sha256).all()
 joint=json.loads((E/'joint_solver.json').read_text(encoding='utf-8'))
 assert joint['optimal'] and joint['validation_passed'] and joint['mip_gap']==0
 for label in ['JointMILP','PolicyEnum']:
  a=pd.read_csv(E/(label+'_assignments.csv'))
  stations=pd.read_csv(E/(label+'_stations.csv'))
  record=json.loads((E/(label+'.json')).read_text(encoding='utf-8'))
  cov=a.loc[a.station.notna(),'population'].sum()/a.population.sum()
  sat=(a.daily_demand*a.score).sum()/a.daily_demand.sum()
  assert abs(10*cov+sat-record['objective'])<1e-12
  assert (stations.raw_load<=stations.capacity+1e-8).all()
 report={'passed':True,'valid_runs':120,'policy_reference_hits':hits,
  'joint_optimum':joint['objective'],'input_hashes_match':True,
  'public_source_hash_matches':True,'paired_ga_initial_populations_match':True,
  'note':'Archived-data verification, not a fresh optimization experiment.'}
 print(json.dumps(report,indent=2))

if __name__=='__main__':main()

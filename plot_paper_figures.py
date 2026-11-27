# -*- coding: utf-8 -*-
"""Restore paper figures from completed results, without rerunning optimization.

Python/matplotlib only. Evidence contract: show the demand pipeline, numerical
forecast, search variability, effort and validated station assignments. All
quantitative observations come from the supplied baseline files. Network
positions are explicitly schematic, never geographic. Main figures use a
122-mm export width; individual figures are also supplied for editing.
"""
from pathlib import Path
import argparse,json,shutil
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch,FancyArrowPatch
from matplotlib.backends.backend_pdf import PdfPages

ROOT=Path(__file__).resolve().parent
METHODS=['BP-GA','Traditional-GA','NSGA-II','Greedy-LS']
NAMES=['BP-GA','Penalty GA','NSGA-II','Greedy-LS']
COLORS=['#326785','#A77859','#716A96','#777777']
plt.rcParams.update({'font.family':'sans-serif','font.sans-serif':['Arial','DejaVu Sans'],
 'font.size':8,'axes.labelsize':8,'xtick.labelsize':7,'ytick.labelsize':7,
 'axes.spines.top':False,'axes.spines.right':False,'axes.linewidth':.7,
 'legend.frameon':False,'pdf.fonttype':42,'svg.fonttype':'none','savefig.facecolor':'white'})

def main():
 ap=argparse.ArgumentParser(description=__doc__)
 ap.add_argument('--results',type=Path,default=ROOT/'results/baseline_20261126')
 ap.add_argument('--inputs',type=Path,default=ROOT)
 ap.add_argument('--output',type=Path,default=None)
 args=ap.parse_args();data=args.results.resolve()
 out=(args.output or data/'figures_full').resolve();out.mkdir(parents=True,exist_ok=True)
 source=out/'source_data';source.mkdir(exist_ok=True)
 s=pd.read_csv(data/'summary.csv').set_index('algorithm').loc[METHODS]
 runs=pd.read_csv(data/'runs.csv');traces=pd.read_csv(data/'trajectories.csv')
 joint=json.loads((data/'JointMILP.json').read_text(encoding='utf-8'))
 optimum=float(joint['objective']);ref=float(s.reference_Z.iloc[0])
 gallery=PdfPages(out/'All_current_figures.pdf')
 inventory=[]
 def save(fig,stem,caption,main_figure=False):
  for ext in ['pdf','svg','png']:
   fig.savefig(out/f'{stem}.{ext}',dpi=240)
  gallery.savefig(fig)
  inventory.append({'file':stem+'.pdf','description':caption,'main_figure':main_figure})
  plt.close(fig)
 def panel_label(ax,letter):ax.text(-.16,1.04,letter,transform=ax.transAxes,fontweight='bold',fontsize=9)
 def simple(name,y,label,reference=None):
  fig,ax=plt.subplots(figsize=(5.7,2.9))
  bars=ax.bar(NAMES,y,color=COLORS,width=.62)
  for b,v in zip(bars,y):ax.annotate(f'{v:.2f}',(b.get_x()+b.get_width()/2,b.get_height()),xytext=(0,4),textcoords='offset points',ha='center',fontsize=7)
  ax.set_ylabel(label);ax.margins(y=.18)
  if reference is not None:ax.axhline(reference,ls='--',color='#444444',lw=.8)
  fig.tight_layout();save(fig,name,label)

 # Preserve the original input / forecasting / construction-search logic,
 # updating obsolete fixed-point and optimal-plan labels to the current method.
 fig=plt.figure(figsize=(122/25.4,57/25.4));ax=fig.add_axes([.01,.01,.98,.98]);ax.set(xlim=(0,1),ylim=(0,1));ax.axis('off')
 def box(x,y,w,h,label,fc='#FFFFFF',ec='#6E7780',fs=6.5,bold=False):
  p=FancyBboxPatch((x,y),w,h,boxstyle='round,pad=0.006,rounding_size=0.008',facecolor=fc,edgecolor=ec,lw=.65)
  ax.add_patch(p);ax.text(x+w/2,y+h/2,label,ha='center',va='center',fontsize=fs,fontweight='bold' if bold else 'normal')
 def arrow(a,b,dash=False):
  ax.add_patch(FancyArrowPatch(a,b,arrowstyle='-|>',mutation_scale=7,lw=.65,color='#39434B',linestyle='--' if dash else '-'))
 ax.text(.10,.96,'Input data',ha='center',fontsize=7,fontweight='bold')
 for y,label in zip([.71,.49,.27,.05],['Population\nand income','Service needs\nand prices','Station cost\nand capacity','Distances\nand budget']):box(.01,y,.18,.16,label,fc='#F2F3F4')
 ax.text(.60,.96,'Stage 1: demand forecasting',ha='center',fontsize=7,fontweight='bold',color='#387348')
 xs=[.24,.43,.62,.81]
 for x,label in zip(xs,['Functional-state\nprojection','Year-5\npopulation','Theoretical\nservice needs','Affordability-\nadjusted demand']):box(x,.73,.16,.14,label,fc='#EFF6ED',ec='#6D9870')
 for x in xs[:-1]:arrow((x+.16,.80),(x+.19,.80))
 arrow((.19,.79),(.24,.80))
 ax.plot([.19,.22,.22,.70],[.57,.57,.69,.69],color='#39434B',lw=.65)
 arrow((.70,.69),(.70,.73))
 ax.text(.60,.63,'Stage 2: response-consistent location and allocation',ha='center',fontsize=7,fontweight='bold',color='#326785')
 xs2=[.24,.39,.54,.69,.84]
 labels=['Station\nencoding','Budget\nhandling','Consistent\nallocation','Search\noperators','Best policy\nplan']
 for x,label in zip(xs2,labels):box(x,.38,.12,.16,label,fc='#EDF2F8',ec='#6F8CA9')
 for x in xs2[:-1]:arrow((x+.12,.46),(x+.15,.46))
 arrow((.89,.73),(.89,.58));arrow((.89,.58),(.60,.58));arrow((.60,.58),(.60,.54))
 arrow((.19,.35),(.24,.43));arrow((.19,.13),(.24,.40))
 arrow((.90,.38),(.90,.32),True);arrow((.90,.32),(.30,.32),True);arrow((.30,.32),(.30,.38),True)
 ax.text(.60,.285,'Search until the specified stopping rule',ha='center',va='center',fontsize=6.1)
 box(.24,.06,.33,.15,'PolicyEnum\nAll feasible construction plans',fc='#FAF7EF',fs=6.4)
 box(.64,.06,.33,.15,'Joint MILP\nConstruction + assignments + response',fc='#F3EFF8',fs=6.4)
 ax.text(.60,.235,'Separate references for solution quality',ha='center',fontsize=6.3,fontweight='bold')
 save(fig,'01_framework','Updated two-stage framework; supplied flowchart structure retained, with response consistency and separate benchmarks.',True)

 forecast=data/'forecast_inputs.xlsx'
 if not forecast.is_file():
  raise FileNotFoundError('forecast_inputs.xlsx is missing. Use the completed experiment directory or the repository baseline records.')
 book=pd.ExcelFile(forecast)
 pop=pd.read_excel(book,sheet_name=next(x for x in book.sheet_names if x.startswith('1.1') and '取整' in x))
 raw=pd.read_excel(book,sheet_name=next(x for x in book.sheet_names if x.startswith('1.2') and '小区' in x))
 adjusted=pd.read_excel(book,sheet_name=next(x for x in book.sheet_names if x.startswith('1.3') and '小区' in x))
 raw_candidates=[args.inputs/n for n in ['community_basic_data.xlsx','community.xlsx','附件1：小区基础数据.xlsx','附件1.xlsx']]
 raw_file=next((p for p in raw_candidates if p.is_file()),None)
 if raw_file is None:raise FileNotFoundError('Community population workbook missing; use --inputs to select the original workbook directory.')
 initial=pd.read_excel(raw_file,sheet_name=0,header=1)
 p0=initial.iloc[:,3:6].apply(pd.to_numeric).sum().to_numpy(float)
 years=np.arange(6);states=np.vstack([p0,pop.groupby(pop.columns[1])[list(pop.columns[2:5])].sum().to_numpy(float)])
 assert states.shape==(6,3)
 communities=list('ABCDEFGHIJ')
 theoretical=raw.groupby(raw.columns[0])[raw.columns[2]].sum().reindex(communities).to_numpy(float)
 payable=adjusted.groupby(adjusted.columns[0])[adjusted.columns[2]].sum().reindex(communities).to_numpy(float)
 assert abs(payable.sum()/30-8257.97395079035)<1e-7
 pd.DataFrame(states,index=years,columns=['self_care','partial_disability','disability']).rename_axis('year').to_csv(source/'population.csv')
 pd.DataFrame({'community':communities,'theoretical_monthly':theoretical,'adjusted_monthly':payable}).to_csv(source/'demand.csv',index=False)
 def population(ax,small=False):
  for k,(label,color) in enumerate(zip(['Self-care','Partial disability','Disability'],['#326785','#A77859','#5D8A67'])):
   ax.plot(years,states[:,k],'-o',ms=2.4,lw=1.1,label=label,color=color)
  ax.set(xlabel='Planning year',ylabel='Older adults',xticks=years);ax.set_ylim(0,5600)
  ax.legend(loc='center right',fontsize=6.2 if small else 8,handlelength=1.2)
 def demand(ax,small=False):
  x=np.arange(10)
  ax.bar(x-.19,theoretical/1000,.38,color='#326785',label='Theoretical')
  ax.bar(x+.19,payable/1000,.38,color='#A77859',label='Affordability-adjusted')
  ax.set(xlabel='Community',ylabel='Monthly instances (thousands)',xticks=x,xticklabels=communities,ylim=(0,50))
  ax.legend(loc='upper right',fontsize=6.2 if small else 8,handlelength=1.0)
 fig,ax=plt.subplots(figsize=(5.7,3));population(ax);fig.tight_layout();save(fig,'02_population','Five-year functional-state population projection, with Year 0 from the input workbook.')
 fig,ax=plt.subplots(figsize=(5.7,3));demand(ax);fig.tight_layout();save(fig,'03_demand','Theoretical and continuous affordability-adjusted monthly demand by community.')
 fig,axs=plt.subplots(1,2,figsize=(122/25.4,43/25.4));population(axs[0],True);demand(axs[1],True)
 for ax in axs:ax.tick_params(labelsize=6);ax.xaxis.label.set_size(6.5);ax.yaxis.label.set_size(6.5)
 panel_label(axs[0],'a');panel_label(axs[1],'b')
 fig.subplots_adjust(left=.115,right=.99,bottom=.23,top=.91,wspace=.53)
 save(fig,'04_population_and_demand','Population and demand panels restored for the main paper.',True)

 fig,ax=plt.subplots(figsize=(5.7,2.9))
 ax.errorbar(np.arange(4),s.mean_Z,yerr=[s.mean_Z-s.CI95_low,s.CI95_high-s.mean_Z],fmt='none',ecolor='#444444',capsize=3,lw=1)
 ax.scatter(np.arange(4),s.mean_Z,c=COLORS,s=24,zorder=3)
 ax.axhline(ref,color='#777777',ls='--',lw=.8,label='PolicyEnum')
 ax.set(xticks=np.arange(4),xticklabels=NAMES,ylabel='Mean objective Z');ax.legend(fontsize=7)
 fig.tight_layout();save(fig,'05_algorithm_objective','Mean final objective with 95% Student-t intervals, 30 runs per method; the policy reference is not the joint optimum.')
 simple('06_algorithm_runtime',s.mean_seconds.to_numpy(),'Mean elapsed time (s)')
 simple('07_allocation_evaluations',s.mean_allocation_evaluations.to_numpy(),'Mean allocation evaluations')
 fig,ax=plt.subplots(figsize=(5.7,3))
 groups=[runs[runs.algorithm==a].objective.to_numpy() for a in METHODS]
 ax.boxplot(groups,tick_labels=NAMES,showfliers=False,widths=.5)
 for k,(g,c) in enumerate(zip(groups,COLORS)):
  ax.scatter(k+1+np.linspace(-.10,.10,len(g)),g,color=c,s=9,alpha=.65)
 ax.axhline(ref,color='#666666',ls='--',lw=.8);ax.set_ylabel('Final objective Z')
 fig.tight_layout();save(fig,'08_multiseed_distribution','All 30 observed final objectives per method; horizontal offsets only separate markers.')
 fig,ax=plt.subplots(figsize=(5.7,3))
 for a,c in zip(METHODS[:3],COLORS[:3]):
  g=traces[traces.algorithm==a].groupby('generation').best_objective
  if not len(g):continue
  x=g.mean().index.to_numpy();y=g.mean().to_numpy()
  ax.plot(x,y,color=c,label=NAMES[METHODS.index(a)],lw=1.3)
  ax.fill_between(x,g.quantile(.1).to_numpy(),g.quantile(.9).to_numpy(),color=c,alpha=.12,lw=0)
 ax.axhline(ref,color='#666666',ls='--',lw=.8,label='PolicyEnum')
 ax.set(xlabel='Configured generation (budgets differ)',ylabel='Best-so-far objective Z');ax.legend(fontsize=7)
 fig.tight_layout();save(fig,'09_search_trajectories','Mean best-so-far trajectories and empirical 10th–90th percentiles; configurations have unequal generation budgets.')
 rejection=[]
 for a in METHODS:
  g=runs[runs.algorithm==a]
  rejection.append(100*np.mean(g.budget_rejections/g.unique_plan_evaluations))
 simple('10_budget_rejections',rejection,'Rejected unique plans (%)')

 stations=pd.read_csv(data/'JointMILP_stations.csv')
 assignments=pd.read_csv(data/'JointMILP_assignments.csv')
 fig,ax=plt.subplots(figsize=(5.7,3));x=np.arange(len(stations))
 ax.bar(x-.22,stations.capacity,.22,label='Capacity',color='#C8CDD1')
 ax.bar(x,stations.raw_load,.22,label='Raw load',color='#326785')
 ax.bar(x+.22,stations.effective_load,.22,label='Effective load',color='#A77859')
 ax.set(xticks=x,xticklabels=stations.station,ylabel='Daily service instances',xlabel='Joint-optimal station');ax.legend(fontsize=7)
 fig.tight_layout();save(fig,'11_station_loads','Validated joint-optimal station capacities, raw loads and effective loads.')
 fig,ax=plt.subplots(figsize=(5.7,2.3))
 matrix=np.zeros((len(stations),10))
 for k,j in enumerate(stations.station):matrix[k,:]=(assignments.station==j).to_numpy(int)
 im=ax.imshow(matrix,aspect='auto',cmap='Blues',vmin=0,vmax=1)
 for i,row in assignments.iterrows():
  if pd.notna(row.station):ax.text(i,list(stations.station).index(row.station),f'{row.score:.2f}',ha='center',va='center',color='white',fontsize=8)
 ax.set(xticks=range(10),xticklabels=assignments.community,yticks=range(len(stations)),yticklabels=stations.station,xlabel='Community (B and D unassigned)',ylabel='Station')
 fig.tight_layout();save(fig,'12_community_assignments','Joint-optimal community assignments; annotated cells show operational scores.')

 # Circular positions are an abstract graph layout, not geographic coordinates.
 fig,ax=plt.subplots(figsize=(5.7,3.6));theta=np.pi/2-np.arange(10)*2*np.pi/10
 xy=np.c_[np.cos(theta),np.sin(theta)]
 cmap={'C':'#326785','I':'#716A96','J':'#A77859'}
 for i,row in assignments.iterrows():
  if pd.notna(row.station):
   j=communities.index(row.station)
   ax.annotate('',xy=xy[j]*.91,xytext=xy[i]*.89,arrowprops={'arrowstyle':'->','color':cmap[row.station],'lw':1.1,'alpha':.65,'connectionstyle':'arc3,rad=.08'})
 for i,row in assignments.iterrows():
  open_station=row.community in cmap
  ax.scatter(*xy[i],s=175 if open_station else 115,marker='s' if open_station else 'o',color=cmap.get(row.community,'#E0E3E6'),edgecolor='#555555',linewidth=.6,zorder=3)
  ax.text(xy[i,0],xy[i,1],row.community,ha='center',va='center',fontsize=8,color='white' if open_station else '#222222',zorder=4)
 ax.set(xlim=(-1.4,1.4),ylim=(-1.25,1.25),aspect='equal');ax.axis('off')
 ax.text(0,-1.19,'Schematic only; squares are open stations; B and D unassigned.',ha='center',fontsize=7)
 fig.tight_layout();save(fig,'13_station_assignment_network','Abstract network of joint-optimal assignments; node positions do not represent geography.')
 fig,ax=plt.subplots(figsize=(5.7,3));colors=[cmap.get(j,'#BFC4C9') for j in assignments.station]
 ax.bar(assignments.community,assignments.daily_demand,color=colors)
 for i,row in assignments.iterrows():ax.text(i,row.daily_demand+20,'Unserved' if pd.isna(row.station) else 'to '+row.station,ha='center',fontsize=6.5,rotation=35)
 ax.set(xlabel='Community',ylabel='Adjusted daily service demand',ylim=(0,1400))
 fig.tight_layout();save(fig,'14_demand_and_stations','Adjusted daily demand and actual joint-optimal assigned station for each community.')
 gallery.close()
 for filename in ['summary.csv','runs.csv','trajectories.csv','JointMILP_assignments.csv','JointMILP_stations.csv']:
  shutil.copy2(data/filename,source/filename)
 (out/'figure_inventory.json').write_text(json.dumps(inventory,indent=2),encoding='utf-8')
 (out/'README_figures.txt').write_text('All quantitative figures use the completed response-consistent baseline experiment. No old evaluator sensitivity or old station plan is substituted. The workflow retains the supplied forecasting/search structure, with obsolete fixed-point labels updated. Population-state totals use separately rounded state counts; the coverage denominator uses separately rounded community totals. The network layout is schematic. Budget-rejection bars summarize recorded per-run counters, not unavailable generation-level rejection traces. All_current_figures.pdf is a figure catalogue, not an eight-page conference manuscript.\n',encoding='utf-8')
 print(f'Exported {len(inventory)} figures in PDF, SVG and PNG plus All_current_figures.pdf to {out}')

if __name__=='__main__':main()

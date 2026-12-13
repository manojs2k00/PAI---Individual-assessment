import sys, numpy as np, pandas as pd, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch
from PIL import Image
from pathlib import Path
ROOT=str(Path(__file__).resolve().parents[2])+"/"; OUT=ROOT+"docs/report_figures/"
TEAL, AMBER, SLATE, INK, GRID, RED = "#1f7a8c", "#e9a23b", "#6b7280", "#1f2937", "#e5e7eb", "#c0392b"
plt.rcParams.update({"font.size":10,"axes.titlesize":11.5,"axes.titleweight":"bold","axes.edgecolor":SLATE,
 "axes.labelcolor":INK,"text.color":INK,"xtick.color":INK,"ytick.color":INK})
def style(ax,g="y"):
    for s in ("top","right"): ax.spines[s].set_visible(False)
    ax.grid(axis=g,color=GRID,lw=0.8); ax.set_axisbelow(True)

# ---- A: pipeline with counts
fig,ax=plt.subplots(figsize=(12,3.4)); ax.axis("off"); ax.set_xlim(0,12.3); ax.set_ylim(0,3.3)
stages=[("Raw CSV","38,765 rows\n3 columns"),("DataLoader\n.load_csv","required columns\nand types checked"),
 ("DataCleaner\n.clean","440 spacing fixes\n383 case fixes\n759 repeats kept\nas quantity\n0 rows rejected"),
 ("SQLite (4 tables)","14,963 baskets\n38,006 basket lines\n3,898 members\n167 items"),
 ("Analytics +\nalgorithms","graph: 167 nodes,\n6,260 edges\ntop-k heap\n20,000-shuffle\nnull model"),
 ("Outputs","8 charts\nCSV / Excel\nHTML dashboard\nAI-ready tables")]
w,gap=1.75,0.32
for i,(t,s) in enumerate(stages):
    x=0.1+i*(w+gap); fc="#fdf3e1" if i in (0,5) else "#e7f2f4"; ec=AMBER if i in (0,5) else TEAL
    ax.add_patch(FancyBboxPatch((x,0.55),w,2.2,boxstyle="round,pad=0.02,rounding_size=0.08",fc=fc,ec=ec,lw=1.6))
    ax.text(x+w/2,2.4,t,ha="center",va="center",fontsize=10.5,fontweight="bold")
    ax.text(x+w/2,1.3,s,ha="center",va="center",fontsize=8.8,color=INK,linespacing=1.35)
    if i<5: ax.annotate("",xy=(x+w+gap-0.03,1.65),xytext=(x+w+0.03,1.65),arrowprops=dict(arrowstyle="-|>",color=SLATE,lw=1.4))
ax.text(6.15,0.18,"Every count is written to summary.json by one command (python main.py demo); rejected rows go to rejected_rows.csv with a reason.",
 ha="center",fontsize=8.5,color=SLATE,style="italic")
fig.savefig(OUT+"fig_pipeline.png",dpi=200,bbox_inches="tight",facecolor="white"); plt.close(fig)

# ---- B: duplicate evidence (same procedure as AlgorithmService.duplicate_row_check)
import sqlite3
con=sqlite3.connect(ROOT+"outputs/supermarket_basket.db")
rows=con.execute("SELECT transaction_id,item_id,quantity FROM basket_items ORDER BY transaction_id,item_id").fetchall()
basket=np.repeat([r[0] for r in rows],[r[2] for r in rows]); itm=np.repeat([r[1] for r in rows],[r[2] for r in rows])
rng=np.random.default_rng(42); width=int(itm.max())+1
sims=np.array([len(itm)-len(np.unique(basket*width+rng.permutation(itm))) for _ in range(500)])
print("sim mean",sims.mean(),"sd",sims.std())
pi=pd.read_sql("SELECT i.item_name item, SUM(quantity) row_count, SUM(quantity-1) rep FROM basket_items b JOIN items i USING(item_id) GROUP BY item_id",con).set_index("item")
r=pi.rename(columns={"row_count":"pop"}); rho=r["pop"].corr(r["rep"]); print("r",rho)
fig,(a1,a2)=plt.subplots(1,2,figsize=(11,3.9))
a1.hist(sims,bins=30,color=TEAL,alpha=0.85,edgecolor="white",linewidth=0.6)
a1.axvline(759,color=RED,lw=2); a1.text(759-4,a1.get_ylim()[1]*0.92,"observed: 759",color=RED,ha="right",fontsize=9,fontweight="bold")
a1.set_title(f"Repeats expected by chance: {sims.mean():.1f} (SD {sims.std():.1f})",loc="left")
a1.set_xlabel("Repeated member-date-item rows in a shuffled dataset"); a1.set_ylabel("Simulations (of 500)"); style(a1)
a2.scatter(r["pop"],r["rep"],s=22,color=TEAL,alpha=0.75,edgecolor="white",linewidth=0.5)
for n,off in [("whole milk",(-6,4)),("other vegetables",(6,6)),("soda",(-6,6))]:
    a2.annotate(n,(r.loc[n,"pop"],r.loc[n,"rep"]),xytext=off,textcoords="offset points",ha="right" if off[0]<0 else "left",fontsize=8.5,color=INK)
a2.set_title(f"Repeats track popularity (r = {rho:.2f})",loc="left")
a2.set_xlabel("Rows of the item in the raw file"); a2.set_ylabel("Repeated rows of the item"); style(a2,"both")
fig.text(0.01,-0.03,"Left: 500 shuffles of raw rows between baskets (seed 42), keeping every basket's row count and every item's row count. Simulated null, not observed data.",fontsize=8.3,color=SLATE,style="italic")
fig.tight_layout(); fig.savefig(OUT+"fig_duplicates.png",dpi=200,bbox_inches="tight",facecolor="white"); plt.close(fig)

# ---- C: benchmark
n=[1e4,1e5,1e6]; data={"sorted()[:k], O(n log n)":([0.0013,0.0178,0.3345],SLATE),
 "own TopKHeap, O(n log k)":([0.0007,0.0072,0.0715],TEAL),"heapq.nlargest (C), O(n log k)":([0.0002,0.0014,0.0143],AMBER)}
fig,ax=plt.subplots(figsize=(6.6,3.9))
for lab,(v,c) in data.items():
    ax.plot(n,v,marker="o",ms=7,lw=2,color=c,label=lab,markeredgecolor="white",markeredgewidth=1.5)
    ax.annotate(f"{v[-1]:.2f} s",(n[-1],v[-1]),xytext=(8,-3),textcoords="offset points",fontsize=9)
ax.set_xscale("log"); ax.set_yscale("log"); ax.set_xlim(7e3,2.6e6)
ax.set_xlabel("n (values ranked, k = 10)"); ax.set_ylabel("Seconds (median of 5, log scale)")
ax.set_title("My heap beats sorting 5x at n = 1M,\nbut the C library beats my heap 5x",loc="left")
ax.legend(frameon=False,fontsize=8.8,loc="upper left"); style(ax,"both")
fig.savefig(OUT+"fig_topk_benchmark.png",dpi=200,bbox_inches="tight",facecolor="white"); plt.close(fig)

# ---- D: index evidence
fig,ax=plt.subplots(figsize=(6.6,2.6))
labs=["Item search\n('whole milk')","Date range\n(March 2015)"]; wi=[0.0251,0.0081]; wo=[0.7866,0.3642]
y=np.arange(2)
ax.barh(y+0.2,wo,height=0.36,color=SLATE,label="without index"); ax.barh(y-0.2,wi,height=0.36,color=TEAL,label="with index")
for i in range(2):
    ax.text(wo[i]+0.02,y[i]+0.2,f"{wo[i]:.3f} ms",va="center",fontsize=9)
    ax.text(wi[i]+0.02,y[i]-0.2,f"{wi[i]:.4f} ms  ({[31.3,45.2][i]:.0f}x faster)",va="center",fontsize=9,fontweight="bold")
ax.set_yticks(y,labs); ax.set_xlabel("Median time per query, 15 runs of 50 queries (ms)"); ax.set_xlim(0,1.05); ax.invert_yaxis()
ax.set_title("Indexes make the two common searches 31x and 45x faster",loc="left"); ax.legend(frameon=False,fontsize=9,loc="lower right"); style(ax,"x")
fig.savefig(OUT+"fig_index_speedup.png",dpi=200,bbox_inches="tight",facecolor="white"); plt.close(fig)

# ---- screenshot crops
S=ROOT+"docs/screenshots/"
Image.open(S+"2. search filter.png").crop((0,716,1233,1224)).save(OUT+"shot_filter.png")
Image.open(S+"7. invalid input.png").crop((0,422,1116,1080)).save(OUT+"shot_invalid.png")
Image.open(S+"3. sql console.png").crop((0,756,855,1118)).save(OUT+"shot_sql_pairs.png")
Image.open(S+"3. sql console.png").crop((0,1430,855,1474)).save(OUT+"shot_sql_blocked.png")

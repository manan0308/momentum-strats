import pandas as pd, numpy as np
REF="/Users/mananagarwal/Desktop/consolidated momentum/data/pit/pit_nifty500_package/universe/reference/"
iv=pd.read_csv(REF+"nifty500_membership_intervals.csv",parse_dates=["entry_date","exit_date"])
d=pd.read_csv(REF+"nifty500_daily_membership.csv",usecols=["date","symbol"],parse_dates=["date"])
dates=sorted(d.date.unique())
test=[dates[0],dates[500],dates[1000],dates[1500],dates[2000],dates[2500],dates[-1]]
def members(dt,mode):
    m=(iv.entry_date<=dt)
    if mode=="excl": m&= (iv.exit_date.isna())|(iv.exit_date>dt)
    else: m&=(iv.exit_date.isna())|(iv.exit_date>=dt)
    return set(iv.loc[m,"symbol"])
for dt in test:
    truth=set(d.loc[d.date==dt,"symbol"])
    for mode in ("excl","incl"):
        s=members(dt,mode)
        print(pd.Timestamp(dt).date(),mode,"n=%d truth=%d extra=%d miss=%d"%(len(s),len(truth),len(s-truth),len(truth-s)))

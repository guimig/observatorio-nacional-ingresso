import argparse
import json
from .contracts import Registry, ROOT, validate_bundle
from .security import load_fixture, ContractError
def main():
    p=argparse.ArgumentParser(description="IMP-01 synthetic structural validation")
    p.add_argument("fixture", nargs="?",default=str(ROOT/"fixtures"/"integrated.json"))
    args=p.parse_args()
    try:
        records=load_fixture(args.fixture,ROOT/"fixtures")
        print(json.dumps(validate_bundle(records,Registry()),sort_keys=True))
        return 0
    except ContractError as e:
        print(json.dumps({"status":"BLOCKED","code":str(e),"canApply":False}))
        return 2
if __name__=="__main__": raise SystemExit(main())

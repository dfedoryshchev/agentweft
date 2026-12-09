NEEDS: should `total` of an empty list return 0 or raise?
CITES:
- SPEC.md:3 "a total of nothing is 0"
OPTIONS:
- return 0, as SPEC.md:3 says
- raise ValueError for an empty list

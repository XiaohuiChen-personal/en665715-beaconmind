#!/bin/bash
# Part A: F0 measure, then F1/F4: four FORWARD_25 in a row (no lifting), tags after each. Stops at the first non-done.
OUT=~/bm-scratch/floor2-A.log; source ~/bm-scratch/floor2_lib.sh
meas F0
for i in 1 2 3 4; do mv1 FORWARD_25 || exit 3; meas "F1.$i"; done
echo "PART A DONE: read the tape now" | tee -a $OUT

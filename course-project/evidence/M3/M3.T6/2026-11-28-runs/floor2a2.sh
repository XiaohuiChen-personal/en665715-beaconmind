#!/bin/bash
# Repeat of part A from about 2.3 m: one right 30 to face the wall, measure, four FORWARD_25 with tags after each.
OUT=~/bm-scratch/floor2-A2.log; source ~/bm-scratch/floor2_lib.sh
mv1 TURN_RIGHT_30 || exit 3
meas G0
for i in 1 2 3 4; do mv1 FORWARD_25 || exit 3; meas "G1.$i"; done
echo "A2 DONE" | tee -a $OUT

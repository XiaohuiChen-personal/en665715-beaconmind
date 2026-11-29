#!/bin/bash
# Verify the new right-wheel scale (car.json at fd327ee): two FORWARD_25 toward the wall, tags before and after each.
OUT=~/bm-scratch/floor2-V.log; source ~/bm-scratch/floor2_lib.sh
meas V0
for i in 1 2; do mv1 FORWARD_25 || exit 3; meas "V$i"; done
echo "VERIFY DONE" | tee -a $OUT

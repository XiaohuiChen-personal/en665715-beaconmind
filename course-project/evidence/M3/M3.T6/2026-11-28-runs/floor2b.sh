#!/bin/bash
# Part B: F2 three FORWARD_10 + BACKWARD_10 cycles; F3 three left 30, three right 30; tags after each set.
OUT=~/bm-scratch/floor2-B.log; source ~/bm-scratch/floor2_lib.sh
meas B0
for i in 1 2 3; do
  mv1 FORWARD_10 || exit 3
  A=$(tail -1 $OUT | sed -E "s/.*fwd=([+-][0-9.]+).*/\1/" | tr -d +)
  mv1 BACKWARD_10 --prev-forward "$A" || exit 3; meas "F2.$i"
done
for i in 1 2 3; do mv1 TURN_LEFT_30 || exit 3; done; meas F3.left90
for i in 1 2 3; do mv1 TURN_RIGHT_30 || exit 3; done; meas F3.back
echo "PART B DONE (F5 STOP next)" | tee -a $OUT

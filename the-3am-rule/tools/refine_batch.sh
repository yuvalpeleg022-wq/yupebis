#!/bin/bash
# Refine every downloaded AI asset with its real-world size and budget. Usage: tools/refine_batch.sh [name...]
cd "$(dirname "$0")/.."
declare -A ARGS=(
 [house_01_craftsman]="--size z=8.5 --tris 40000 --tex 2048"   [house_02_colonial]="--size z=9.0 --tris 40000 --tex 2048"
 [house_03_brick_ranch]="--size z=5.6 --tris 40000 --tex 2048" [house_04_split_level]="--size z=7.0 --tris 40000 --tex 2048"
 [house_05_cape_cod]="--size z=7.6 --tris 40000 --tex 2048"    [house_06_tudor]="--size z=9.2 --tris 40000 --tex 2048"
 [house_07_dutch_colonial]="--size z=8.6 --tris 40000 --tex 2048" [house_08_mid_century]="--size z=4.6 --tris 40000 --tex 2048"
 [house_09_foursquare]="--size z=10.0 --tris 40000 --tex 2048" [house_10_victorian_cottage]="--size z=8.2 --tris 40000 --tex 2048"
 [house_11_saltbox]="--size z=8.6 --tris 40000 --tex 2048"
 [car_sedan]="--size z=1.46 --tris 20000 --tex 1024"           [car_suv]="--size z=1.76 --tris 20000 --tex 1024"
 [streetlight]="--size z=8.0 --tris 6000 --tex 1024"           [mailbox]="--size z=1.2 --tris 3000 --tex 512"
 [garbage_bin]="--size z=1.07 --tris 4000 --tex 512"           [utility_pole]="--size z=10.0 --tris 8000 --tex 1024"
 [picket_fence]="--size z=1.0 --tris 4000 --tex 512"           [tree_maple]="--size z=9.0 --tris 25000 --tex 1024 --collision hull"
 [shrub]="--size z=1.2 --tris 6000 --tex 512 --collision none" [sofa]="--size z=0.85 --tris 12000 --tex 1024"
 [armchair]="--size z=0.95 --tris 8000 --tex 1024"
)
names=("$@"); [ ${#names[@]} -eq 0 ] && names=("${!ARGS[@]}")
for n in "${names[@]}"; do
  [ -f content/source/ai/$n.glb ] || { echo "skip $n (not downloaded)"; continue; }
  python3 -I tools/refine_asset.py $n ${ARGS[$n]} --yaw -90 --sheet 2>/dev/null | grep '@@JSON' | cut -c9- || echo "{\"name\": \"$n\", \"ok\": false}"
done

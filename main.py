import sys
import os
import glob
import pandas as pd
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from tqdm import tqdm
from ghidra_trail import extract_so_files, decompile_binary_with_ghidra, file_sha256
from vulnerability_analysis import get_vulnerabilities

def decompile_worker(args):
    so_path, ghidra_install_path, decompiled_base = args
    so_hash = file_sha256(so_path)
    return so_hash, decompile_binary_with_ghidra(
        so_path,
        ghidra_install_path=ghidra_install_path,
        output_base_dir=decompiled_base
    )

def analyze_worker(dec_dir):
    try:
        df = get_vulnerabilities(dec_dir)
        return df
    except Exception as e:
        print(f"Error analyzing {dec_dir}: {e}")
        return None

def main():
    if len(sys.argv) < 2:
        print("Usage: python main.py <apk_path>")
        sys.exit(1)

    apk_path = sys.argv[1]
    base_name = os.path.splitext(os.path.basename(apk_path))[0]
    libs_dir = f"data/libs/{base_name}"
    decompiled_base = f"data/decompiled/{base_name}"
    results_dir = "data/results"
    os.makedirs(libs_dir, exist_ok=True)
    os.makedirs(decompiled_base, exist_ok=True)
    os.makedirs(results_dir, exist_ok=True)

    # 1. Extract .so files from APK
    print("Extracting .so files from APK...")
    start = time.time()
    extract_so_files(apk_path, libs_dir)
    print(f"Extraction completed in {time.time() - start:.2f} seconds.")

    so_files = glob.glob(os.path.join(libs_dir, '**', '*.so'), recursive=True)
    print(f"Found {len(so_files)} .so files.")
    if not so_files:
        print("No .so files found in APK.")
        sys.exit(1)

    # 2. Decompile each unique .so file in parallel
    ghidra_install_path = os.environ.get("GHIDRA_INSTALL_PATH", "/opt/ghidra")
    seen_hashes = set()
    decompiled_dirs = []

    decompile_args = [(so_path, ghidra_install_path, decompiled_base) for so_path in so_files]
    print("Starting decompilation of .so files...")
    start = time.time()
    with ProcessPoolExecutor(max_workers=min(4, os.cpu_count())) as executor:
        futures = [executor.submit(decompile_worker, args) for args in decompile_args]
        total = len(futures)
        with tqdm(total=total, desc="Decompiling .so files") as pbar:
            for future in as_completed(futures):
                so_hash, result = future.result()
                pbar.update(1)
                if so_hash in seen_hashes:
                    continue
                seen_hashes.add(so_hash)
                if result is None:
                    print("Decompile function returned None.")
                    continue
                if result.get("success"):
                    decompiled_dirs.append(result["functions_directory"])
                else:
                    print(f"Failed to decompile: {result.get('error')}")
    print(f"Decompilation completed in {time.time() - start:.2f} seconds.")

    if not decompiled_dirs:
        print("No decompiled code produced.")
        sys.exit(1)

    # 3. Run vulnerability analysis in parallel
    print("Starting vulnerability analysis...")
    start = time.time()
    all_dfs = []
    with ProcessPoolExecutor(max_workers=min(4, os.cpu_count())) as executor:
        futures = [executor.submit(analyze_worker, dec_dir) for dec_dir in decompiled_dirs]
        total = len(futures)
        with tqdm(total=total, desc="Vulnerability analysis") as pbar:
            for future in as_completed(futures):
                df = future.result()
                pbar.update(1)
                if df is not None:
                    all_dfs.append(df)
                else:
                    print("No vulnerabilities found or analysis failed for one directory.")
    print(f"Vulnerability analysis completed in {time.time() - start:.2f} seconds.")

    if all_dfs:
        final_df = pd.concat(all_dfs, ignore_index=True)
        csv_path = os.path.join(results_dir, f"{base_name}_vulnerabilities.csv")
        final_df.to_csv(csv_path, index=False)
        print(f"Vulnerability report: {csv_path}")
    else:
        print("No vulnerabilities found or analysis failed.")

if __name__ == "__main__":
    main()
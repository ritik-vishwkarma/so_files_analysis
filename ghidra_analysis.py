import os
import subprocess
import time
from pathlib import Path
import shutil
import platform

import zipfile
import hashlib

def file_sha256(path):
    """Compute SHA256 hash of a file."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()


def extract_so_files(apk_path, output_dir):
    """
    Extracts all .so files from an APK to output_dir.
    Returns a list of extracted .so file paths.
    """
    so_paths = []
    with zipfile.ZipFile(apk_path, 'r') as apk:
        for file in apk.namelist():
            if file.startswith('lib/') and file.endswith('.so'):
                dest_path = os.path.join(output_dir, file)
                os.makedirs(os.path.dirname(dest_path), exist_ok=True)
                with open(dest_path, 'wb') as f:
                    f.write(apk.read(file))
                so_paths.append(dest_path)
    return so_paths


def decompile_binary_with_ghidra(
    binary_path,
    ghidra_install_path = os.environ.get("GHIDRA_INSTALL_PATH", "/opt/ghidra"),
    output_base_dir="decompiled_code",
    timeout=1800,
):
    """
    Decompiles a binary file using Ghidra in headless mode and saves output in organized folders.
    Parameters:
        binary_path (str): Path to the binary file to decompile
        ghidra_install_path (str): Path to Ghidra installation directory
        output_base_dir (str): Base directory for decompiled output
        timeout (int): Timeout for Ghidra process in seconds (default: 1800)
    Returns:
        dict: Results containing success status, output path, and any errors
    """
    result = {
        "success": False,
        "error": None,
        "output_path": None,
        "functions_directory": None,
    }

    binary_path = Path(binary_path)
    if not binary_path.exists():
        result["error"] = f"Binary file not found: {binary_path}"
        return result

    try:
        with open(binary_path, "rb") as f:
            f.read(1)
    except Exception as e:
        result["error"] = f"Cannot read binary file: {e}"
        return result

    # Detect OS and set script extension
    is_windows = platform.system().lower() == "windows"
    script_ext = ".bat" if is_windows else ""
    analyze_headless_name = f"analyzeHeadless{script_ext}"

    # Find Ghidra installation
    if not ghidra_install_path:
        possible_paths = [
            "C:/ghidra",
            "C:/Program Files/Ghidra",
            "A:/Downloads From Chrome/ghidra",
            "/opt/ghidra",
            "/usr/local/ghidra",
        ]
        for p in possible_paths:
            if Path(p, "support", analyze_headless_name).exists():
                ghidra_install_path = p
                break
    if (
        not ghidra_install_path
        or not Path(ghidra_install_path, "support", analyze_headless_name).exists()
    ):
        result["error"] = (
            "Ghidra installation not found. Please provide ghidra_install_path parameter."
        )
        return result

    ghidra_headless = str(Path(ghidra_install_path, "support", analyze_headless_name))

    # Prepare output directories
    output_dir = Path(output_base_dir) / binary_path.stem
    functions_dir = output_dir / "functions"
    scripts_dir = output_dir / "scripts"
    output_dir.mkdir(parents=True, exist_ok=True)
    functions_dir.mkdir(parents=True, exist_ok=True)
    scripts_dir.mkdir(parents=True, exist_ok=True)

    # Prepare Ghidra script
    decompile_script_path = scripts_dir / "DecompileScript.java"
    decompile_script_content = """
// Enhanced Ghidra Decompilation Script with Individual Function Files
import ghidra.app.decompiler.DecompInterface;
import ghidra.app.decompiler.DecompileResults;
import ghidra.program.model.listing.Function;
import ghidra.program.model.listing.FunctionIterator;
import ghidra.program.model.address.Address;
import ghidra.program.model.symbol.Symbol;
import ghidra.program.model.symbol.SymbolIterator;
import ghidra.util.task.ConsoleTaskMonitor;
import java.io.BufferedWriter;
import java.io.File;
import java.io.FileWriter;
import java.io.IOException;
import java.util.Date;

public class DecompileScript extends ghidra.app.script.GhidraScript {{
    @Override
    public void run() throws Exception {{
        println("Starting decompilation process...");
        println("Current program: " + currentProgram.getName());
        println("Combined output file: {output_file_abs}");
        println("Individual functions directory: {functions_dir_abs}");
        
        DecompInterface decompiler = new DecompInterface();
        decompiler.openProgram(currentProgram);

        // Create output file for combined decompilation
        File outputFile = new File("{output_file_abs}");
        outputFile.getParentFile().mkdirs();
        BufferedWriter combinedWriter = new BufferedWriter(new FileWriter(outputFile));
        
        // Create functions directory
        File functionsDir = new File("{functions_dir_abs}");
        functionsDir.mkdirs();
        
        try {{
            // Write header information to combined file
            combinedWriter.write("/*\\n");
            combinedWriter.write(" * Combined Decompiled Code using Ghidra\\n");
            combinedWriter.write(" * Original file: {binary_path_name}\\n");
            combinedWriter.write(" * Decompilation date: " + new Date() + "\\n");
            combinedWriter.write(" * Program: " + currentProgram.getName() + "\\n");
            combinedWriter.write(" * Architecture: " + currentProgram.getLanguage().getProcessor() + "\\n");
            combinedWriter.write(" * Address Space: " + currentProgram.getAddressFactory().getDefaultAddressSpace() + "\\n");
            combinedWriter.write(" * Individual function files saved in: functions/\\n");
            combinedWriter.write(" */\\n\\n");
            
            combinedWriter.write("#include <stdio.h>\\n");
            combinedWriter.write("#include <stdlib.h>\\n");
            combinedWriter.write("#include <string.h>\\n\\n");
            
            int functionCount = 0;
            int successfulDecompilations = 0;
            
            println("Analyzing functions...");
            
            // Iterate over all functions
            FunctionIterator functions = currentProgram.getFunctionManager().getFunctions(true);
            for (Function function : functions) {{
                functionCount++;
                String functionName = function.getName();
                
                try {{
                    println("Processing function: " + functionName);
                    
                    // Sanitize function name for filename (remove invalid characters)
                    String safeFunctionName = functionName.replaceAll("[^a-zA-Z0-9_-]", "_");
                    if (safeFunctionName.isEmpty()) {{
                        safeFunctionName = "unnamed_function_" + functionCount;
                    }}
                    
                    // Create individual function file
                    File functionFile = new File(functionsDir, safeFunctionName + ".c");
                    BufferedWriter functionWriter = new BufferedWriter(new FileWriter(functionFile));
                    
                    try {{
                        // Write header to individual function file
                        functionWriter.write("/*\\n");
                        functionWriter.write(" * Function: " + functionName + "\\n");
                        functionWriter.write(" * Address: " + function.getEntryPoint() + "\\n");
                        functionWriter.write(" * Size: " + function.getBody().getNumAddresses() + " bytes\\n");
                        functionWriter.write(" * Original file: {binary_path_name}\\n");
                        functionWriter.write(" * Decompiled: " + new Date() + "\\n");
                        functionWriter.write(" */\\n\\n");
                        
                        functionWriter.write("#include <stdio.h>\\n");
                        functionWriter.write("#include <stdlib.h>\\n");
                        functionWriter.write("#include <string.h>\\n\\n");
                        
                        // Write to combined file header
                        combinedWriter.write("\\n/* ================================================\\n");
                        combinedWriter.write(" * Function: " + functionName + "\\n");
                        combinedWriter.write(" * Address: " + function.getEntryPoint() + "\\n");
                        combinedWriter.write(" * Size: " + function.getBody().getNumAddresses() + " bytes\\n");
                        combinedWriter.write(" * Individual file: functions/" + safeFunctionName + ".c\\n");
                        combinedWriter.write(" * ================================================ */\\n");
                        
                        DecompileResults results = decompiler.decompileFunction(function, 120, new ConsoleTaskMonitor());
                        if (results != null && results.decompileCompleted()) {{
                            String decompiledCode = results.getDecompiledFunction().getC();
                            if (decompiledCode != null && !decompiledCode.trim().isEmpty()) {{
                                // Write to individual function file
                                functionWriter.write(decompiledCode);
                                functionWriter.write("\\n");
                                
                                // Write to combined file
                                combinedWriter.write(decompiledCode);
                                combinedWriter.write("\\n\\n");
                                
                                successfulDecompilations++;
                                println("Successfully saved function: " + functionName + " to " + safeFunctionName + ".c");
                            }} else {{
                                String warningMsg = "/* WARNING: Empty decompilation result for " + functionName + " */\\n";
                                functionWriter.write(warningMsg);
                                combinedWriter.write(warningMsg + "\\n");
                            }}
                        }} else {{
                            String errorMsg = "/* DECOMPILATION FAILED FOR: " + functionName;
                            if (results != null && results.getErrorMessage() != null) {{
                                errorMsg += " - " + results.getErrorMessage();
                            }}
                            errorMsg += " */\\n";
                            
                            functionWriter.write(errorMsg);
                            combinedWriter.write(errorMsg + "\\n");
                            println("Failed to decompile function: " + functionName);
                        }}
                        
                    }} finally {{
                        functionWriter.close();
                    }}
                    
                }} catch (Exception e) {{
                    String errorMsg = "/* ERROR DECOMPILING: " + functionName + " - " + e.getMessage() + " */\\n";
                    combinedWriter.write(errorMsg + "\\n");
                    println("Error decompiling function: " + functionName + " - " + e.getMessage());
                    
                    // Still create the individual file with error message
                    try {{
                        String safeFunctionName = functionName.replaceAll("[^a-zA-Z0-9_-]", "_");
                        if (safeFunctionName.isEmpty()) {{
                            safeFunctionName = "error_function_" + functionCount;
                        }}
                        File errorFile = new File(functionsDir, safeFunctionName + "_ERROR.c");
                        BufferedWriter errorWriter = new BufferedWriter(new FileWriter(errorFile));
                        errorWriter.write(errorMsg);
                        errorWriter.close();
                    }} catch (Exception ignored) {{}}
                }}
            }}
            
            // Write summary to combined file
            combinedWriter.write("\\n\\n/*\\n");
            combinedWriter.write(" * ================================================\\n");
            combinedWriter.write(" * DECOMPILATION SUMMARY\\n");
            combinedWriter.write(" * ================================================\\n");
            combinedWriter.write(" * Total functions found: " + functionCount + "\\n");
            combinedWriter.write(" * Successfully decompiled: " + successfulDecompilations + "\\n");
            combinedWriter.write(" * Success rate: " + (functionCount > 0 ? (successfulDecompilations * 100 / functionCount) : 0) + "%\\n");
            combinedWriter.write(" * Individual function files saved in: functions/\\n");
            combinedWriter.write(" * ================================================\\n");
            combinedWriter.write(" */\\n");
            
            println("Decompilation completed successfully!");
            println("Total functions: " + functionCount);
            println("Successful decompilations: " + successfulDecompilations);
            println("Combined output saved to: " + outputFile.getAbsolutePath());
            println("Individual functions saved to: " + functionsDir.getAbsolutePath());
            
        }} finally {{
            combinedWriter.close();
            decompiler.dispose();
        }}
    }}
}}
"""
    # Prepare output files
    decompiled_output_file = output_dir / "decompiled_code.c"
    
    decompile_script_content = decompile_script_content.format(
        output_file_abs=str(decompiled_output_file).replace("\\", "/"),
        functions_dir_abs=str(functions_dir).replace("\\", "/"),
        binary_path_name=binary_path.name,
    )

    with open(decompile_script_path, "w") as f:
        f.write(decompile_script_content)

    

    # Prepare Ghidra project directory
    ghidra_project_dir = output_dir / "ghidra_project"
    if ghidra_project_dir.exists():
        shutil.rmtree(ghidra_project_dir)
    ghidra_project_dir.mkdir(parents=True, exist_ok=True)

    # Build command
    cmd = [
        ghidra_headless,
        str(ghidra_project_dir),
        binary_path.stem,
        "-import",
        str(binary_path),
        "-postScript",
        str(decompile_script_path),
        str(decompiled_output_file),
        str(functions_dir),
        "-scriptPath",
        str(scripts_dir),
        "-deleteProject",
    ]

    try:
        process = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        
        # process = subprocess.run(cmd, text=True, timeout=timeout)
        
        # print("Ghidra command:", " ".join(cmd))
        # print("STDOUT:", process.stdout)
        # print("STDERR:", process.stderr)

        if process.returncode != 0:
            result["error"] = f"Ghidra failed: {process.stderr[:1000]}"
            return result
    except subprocess.TimeoutExpired:
        result["error"] = "Ghidra decompilation timed out."
        return result
    except Exception as e:
        result["error"] = f"Unexpected error during decompilation: {e}"
        return result

    # Check output
    if decompiled_output_file.exists() and decompiled_output_file.stat().st_size > 100:
        result["success"] = True
        result["output_path"] = str(output_dir)
        result["functions_directory"] = str(functions_dir)
    else:
        result["error"] = "Decompilation completed but no output was generated."
        
    print("--------------Result: ", result)
    return result
 

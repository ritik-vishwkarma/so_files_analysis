import tiktoken
import pandas as pd
import numpy as np
import os
import re
import matplotlib.pyplot as plt
from typing import Dict, Set, List, Tuple
import networkx as nx
from collections import defaultdict
from pathlib import PosixPath
import clang.cindex
from IPython.display import Markdown
from pathlib import Path
import os
import json
import networkx as nx
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
import matplotlib.pyplot as plt
from typing import Dict, Set, List, Tuple
import tqdm 
from pydantic import Field
from atomic_agents.agents.base_agent import BaseIOSchema, BaseAgent, BaseAgentConfig
from atomic_agents.lib.components.system_prompt_generator import SystemPromptGenerator
from dotenv import load_dotenv

load_dotenv()

def get_function_definition(function_name, files):
    """
    Takes a function name and a list of files, and returns the complete function definition.
    
    Args:
    - function_name (str): The name of the function to search for.
    - files (list): A list of file paths to search within.
    
    Returns:
    - str: The function definition, or a message if not found.
    """
    # Regular expression to match function definition
    function_pattern = re.compile(r'(\w[\w\s\*\&]+)\s+' + re.escape(function_name) + r'\s*\([^)]*\)\s*\n*\s*{', re.DOTALL)
    
    # Iterate over each file to search for the function definition
    for file_path in files:
        try:
            with open(file_path, 'r') as f:
                content = f.read()
                
                # Search for the function definition in the content
                match = function_pattern.search(content)
                
                if match:
                    mat = match.group(0)
                    mat = mat.split("{")[0]
                    
                    cont_next = content.split(mat)[-1]
                    func_full = []
                    var = 0
                    for i in cont_next:
                        if i in ["\t"]:
                            continue
                        if i =="{":
                            var = var+1
                        elif i=="}":
                            var = var-1
                        func_full.append(i)
                        if var==0:
                            break
                    
                    # Return the function definition as a string
                    return mat+"".join(func_full)
        except FileNotFoundError:
            print(f"File not found: {file_path}")
        except Exception as e:
            print(f"An error occurred while reading {file_path}: {e}")
    
    return f"Function '{function_name}' not found in the provided files."



def check_imports(lis):
    res = ""
    for li in lis:
        if "include" in li:
            res = li
    return res
    
class FunctionAnalyzer:
    def __init__(self):
        # Regular expressions for function detection
        self.function_pattern = re.compile(
            r'(?:void|int|size_t|long|static|undefined\d*|undefined8)\s+([a-zA-Z_][a-zA-Z0-9_]*)\s*\([^)]*\)\s*\n\s*{',
            re.MULTILINE
        )
        
        # Pattern for function calls
        self.call_pattern = re.compile(
            r'(?:^|\s)([a-zA-Z_][a-zA-Z0-9_]*)\s*\([^)]*\);',
            re.MULTILINE
        )
        
        # Special functions to track
        self.special_functions = {
            'entry',
            '__cxa_finalize',
            '__cxa_atexit',
            '__register_atfork',
            '__stack_chk_fail'
        }

    def extract_functions(self, code: str) -> Dict[str, dict]:
        """Extract all functions and their details from the code."""
        functions = {}
        matches = self.function_pattern.finditer(code)
        
        results = []
        with ThreadPoolExecutor(max_workers=90) as executor:
                
            future_to_params = {executor.submit(get_match_dict, match, code): (match) for match in matches}


                    # future_to_item = executor.submit(self.get_valid_fil, root, fil, all_poss)
            for future in as_completed(future_to_params):
                item = future_to_params[future]
#                 try:
                result = future.result()
                functions[result[-1]] = result[0]
  

        
        return functions

    def create_call_graph(self, functions: Dict[str, dict]) -> nx.DiGraph:
        """Create a directed graph of function calls."""
        G = nx.DiGraph()
        
        # Add all functions as nodes
        for func_name in functions:
            G.add_node(func_name)
        
        # Add edges for function calls
        for func_name, details in functions.items():
            for called_func in details['calls']:
                if called_func in functions or called_func in self.special_functions:
                    G.add_edge(func_name, called_func)
        
        return G

    def analyze_code(self, code: str) -> Tuple[Dict[str, dict], nx.DiGraph]:
        """Perform complete analysis of the code."""
        functions = self.extract_functions(code)
        call_graph = self.create_call_graph(functions)
        return functions, call_graph

def get_match_dict(match, code):
    func_name = match.group(1)
    start_pos = match.start()

    # Find the end of the function (matching closing brace)
    brace_count = 1
    end_pos = start_pos + match.end() - match.start()

    while brace_count > 0 and end_pos < len(code):
        if code[end_pos] == '{':
            brace_count += 1
        elif code[end_pos] == '}':
            brace_count -= 1
        end_pos += 1

    function_body = code[start_pos:end_pos]

    call_pattern = re.compile(
            r'(?:^|\s)([a-zA-Z_][a-zA-Z0-9_]*)\s*\([^)]*\);',
            re.MULTILINE
        )
    
    calls = set(call_pattern.findall(function_body))

    return ({
        'body': function_body,
        'calls': calls,
        'start_pos': start_pos,
        'end_pos': end_pos,
        'length': end_pos - start_pos
    }, func_name)

analyzer = FunctionAnalyzer()

def file_traversals(repository_directory):
    all_files=[]
    if os.path.exists(repository_directory):
        for root, _, files in os.walk(repository_directory):
            for file in files:
                if file.endswith('.c') or file.endswith('.h'):
                    all_files.append(os.path.join(root, file))
    return all_files

def functions_extraction(repository_directory):
    all_files=[]
    if os.path.exists(repository_directory):
        for root, _, files in os.walk(repository_directory):
            for file in files:
                if file.endswith('.c') or file.endswith('.h'):
                    all_files.append(os.path.join(root, file))
    functions = {}
    imports_func = {}
    for fil in all_files:
        with open(fil, "r") as f:
            code = f.read()
        func_a = FunctionAnalyzer()
        functions_temp = func_a.extract_functions(code)
        re_include = r'#include\s+(?:<[^>]+>|"[^"]+")'
        matches = re.findall(re_include, code)
        all_mats = [match.split(' ')[-1].strip('"').split("<")[-1].strip(">") for match in matches]
        imports_func[fil] = all_mats
        for func_name, function_val in functions_temp.items():
            function_body = function_val["body"]
            call_pattern = re.compile(
                    r'(?:^|\s)([a-zA-Z_][a-zA-Z0-9_]*)\s*\([^)]*\);',
                    re.MULTILINE
                )
            # pattern = "\s+(\w+)\s*\("
            # match = re.search(pattern, function_body)
            # func_name  = match.group(1)
            
            # func_name = fil.split("/")[-1].split("@")[0]
            # lib_name = fil.split("/")[-2]
            
            
            calls = set(call_pattern.findall(function_body))
        
            func = {'body': function_body,
                'calls': calls,
                   "file_name":fil}
                   # "lib_name":lib_name}
            functions[func_name] = func
    all_calls = [list(functions[key]["calls"]) for key, val in functions.items()]
    all_funcs_call = [f for j in all_calls for f in j]
    call_graph = analyzer.create_call_graph(functions)
    output_directory="./analysis"
    os.makedirs(output_directory, exist_ok = True)
    pd.DataFrame(functions).T.to_json(f"{output_directory}/functions.json", orient = "index", index=True)
    nx.write_graphml(call_graph, os.path.join(output_directory, 'call_graph.graphml'))
    
    return all_files,functions,imports_func,all_calls,all_funcs_call,call_graph

def find_entry_points(G):
    """Find potential entry points (nodes with no incoming edges or only library calls)"""
    return [node for node in G.nodes() if G.in_degree(node) == 0]

def get_function_chains(G, entry_points):
    """Generate all possible function call chains from entry points"""
    chains = []
    for entry in entry_points:
        # Use DFS to find all possible paths
        for node in G.nodes():
            if node != entry:
                for path in nx.all_simple_paths(G, entry, node):
                    chains.append(path)
    return chains

def analyze_call_graph(G):
    """Analyze function call graph and return entry points and chains"""
    entry_points = find_entry_points(G)
    chains = get_function_chains(G, entry_points)
    
    # Sort chains by length for better analysis
    chains.sort(key=len, reverse=True)

    return {
        'entry_points': entry_points,
        'chains': chains,
        'longest_chain': chains[0] if chains else [],
        'total_chains': len(chains)
    }

def get_full_header(impo,all_files):
    final = ""
    for fil in all_files:
        if impo in fil:
            final = fil
            break
    return final

def conditional_calls(functions,imports_func,all_files):
    all_final = []
    exp=list(functions.keys())
    func_body_dict = {}
    imports_def_dict = {}
    body_all = []
    imports_def_list = []
    
    for fun in exp:
        call_list = list(functions[fun]["calls"])
        existing  = [fun]+["while", "if", "for", "switch"]
        call_diff = list(set(call_list).difference(set(existing)))
        imports = imports_func[functions[fun]["file_name"]]
        all_imp_def = []
        for impo in imports:
            final = get_full_header(impo,all_files)
            if final!="":
                all_final.append(final)
                try:
                    with open(final, "r") as f:
                        code_imp = f.read()
                except:
                    code_imp = ""
            else:
                code_imp = ""
            
            all_imp_def.append(code_imp)
        new_list = [fun] + call_diff
        body_f = []
        for f in new_list:
            try:
                body_f.append(functions[f]["body"])
            except:
                continue
                    
        body_func = " \n\n\n ".join(body_f) 
        # +"\n\n\nThe imports definitions are : - " 
        imports_def = "\n\n".join(all_imp_def)
        imports_def_list.append(imports_def)
        body_all.append(body_func)
        func_body_dict[fun] = body_func
        imports_def_dict[fun] = imports_def
    return imports_def_list,body_all,func_body_dict,imports_def_dict,all_final

def get_init_analysis_header(header_file):
    with open(header_file, "r") as f:
        header_file_code = f.read()
    # bod = stat["chunk_text"]
    

    try:
        response = client.chat.completions.create(
            model="gpt-4o-mini",  # Note: "gpt-4o" seems to be a typo, changed to "gpt-4"gpt-4o-mini
            messages=[
                {"role": "system", "content": """You are a code analysis tool. Given a header file of a C program, 
                                                you are suppose to extract the variable and function definition out of the given header file.
                                                Ignore the function calls in the header file and only cover the definitions.
                                                Give very short 2 line summary for each function. The output should only cover - 
                                                1. exact code of variable and function definitions
                                                2. short and concise summary of each function"""},
                {"role": "user", "content": f"""Analyze the following header file code: {header_file_code}"""}
            ]
        )
        resp = response.choices[0].message.content
    except Exception as e:
        resp = "NOTDONE " + str(header_file)
        print(e)
        print("exception occured", header_file)
#     analysis_all.append(resp)
    return {header_file:resp}

def get_init_analysis_resp(function_name, bod, chain, imports_def):
    if count_tokens(chain)>12000:
        chain = "\n\n\n".join(chain.split("\n\n\n")[:60])
    if count_tokens(imports_def)>12000:
        imports_def = "\n\n\n".join(imports_def.split("\n\n\n")[:5])

    if count_tokens(bod)>40000:
        bod = bod[:120000]
        # "\n\n\n".join(imports_def.split("\n\n\n")[:1])
    
    # bod = stat["chunk_text"]

    try:
        response = client.chat.completions.create(
            model="gpt-4o-mini",  # Note: "gpt-4o" seems to be a typo, changed to "gpt-4"gpt-4o-mini
            messages=[
                {"role": "system", "content": """You are a code analysis tool that specializes in performing an depth and through analysis of the given function of a code file. 
                                            For analysing the function, you are given the function body, the chain of functions in which it is called, the definitions of functions,
                                            the definitions of imports used in the function in form of its summary,
                                            which it is calling inside its body. The analysis has to be done in a structured way, giving details the function operations, 
                                            its significance in the chain, input parameters used, output etc"""},
                {"role": "user", "content": f"""Analyze the following function named as {function_name} in depth line by line. The body of the function 
                is \n\n{bod}, the chain is {chain} and the header definitions summary are {imports_def}"""}
            ]
        )
        resp = response.choices[0].message.content
        # for ana in analysis_all2_new:
        with open(f"./analysis/{function_name}.txt", "w") as f:
            f.write(resp)
    except Exception as e:
        resp = "NOTDONE " + str(function_name)
        print(e)
        print("exception occured", function_name)
#     analysis_all.append(resp)
    return {function_name:resp}

import tiktoken

def count_tokens(text: str, model: str = "gpt-4o-mini") -> int:

    encoding = tiktoken.encoding_for_model(model)
    return len(encoding.encode(text))


def chunk_paragraphs(paragraphs: list, 
                    min_tokens: int = 20000, 
                    max_tokens: int = 40000, 
                    model: str = "gpt-4o") -> list:

    chunks = []
    current_chunk = []
    current_token_count = 0
    
    for paragraph in paragraphs:
        paragraph_tokens = count_tokens(paragraph, model)
        
        # If adding this paragraph would exceed max_tokens and we're above min_tokens
        if (current_token_count + paragraph_tokens > max_tokens and 
            current_token_count >= min_tokens):
            chunks.append(current_chunk)
            current_chunk = [paragraph]
            current_token_count = paragraph_tokens
        else:
            current_chunk.append(paragraph)
            current_token_count += paragraph_tokens
    
    # Add the last chunk if it's not empty
    if current_chunk:
        # If the last chunk is too small, try to redistribute from previous chunk
        if (len(chunks) > 0 and 
            current_token_count < min_tokens and 
            len(current_chunk) > 0):
            last_complete_chunk = chunks[-1]

            # Try to move paragraphs from the last complete chunk to the current chunk
            while (current_token_count < min_tokens and 
                   len(last_complete_chunk) > 0):
                paragraph_to_move = last_complete_chunk[-1]
                paragraph_tokens = count_tokens(paragraph_to_move, model)

                if (current_token_count + paragraph_tokens <= max_tokens):
                    current_chunk.insert(0, last_complete_chunk.pop())
                    current_token_count += paragraph_tokens
                else:
                    break

        chunks.append(current_chunk)
    
    return chunks

def chunk_paragraphs_max(paragraphs, max_tokens=20000):

    chunks = []
    current_chunk = []
    current_token_count = 0

    for paragraph in paragraphs:
        # Tokenize the paragraph and get the token count
        paragraph_token_count = count_tokens(paragraph)

        # Check if adding this paragraph exceeds the token limit
        if current_token_count + paragraph_token_count > max_tokens:
            # Start a new chunk if the current chunk is full
            chunks.append(current_chunk)
            current_chunk = []
            current_token_count = 0

        # Add the paragraph to the current chunk
        current_chunk.append(paragraph)
        current_token_count += paragraph_token_count
        print(current_token_count, paragraph_token_count)
        

    if current_chunk:
        chunks.append(current_chunk)

    return chunks


def get_chunk_stats(chunks: list, model: str = "gpt-4o") -> list:
    """
    Get statistics about the chunks
    
    Args:
        chunks (list): List of chunks
        model (str): The model to use for tokenization
        
    Returns:
        list: List of dictionaries containing chunk statistics
    """
    stats = []
    for i, chunk in enumerate(chunks):
        chunk_text = "\n\n\n\n".join(chunk)
        token_count = count_tokens(chunk_text, model)
#         print(token_count)
        stats.append({
            "chunk_index": i,
            "paragraphs": len(chunk),
            "tokens": token_count,
            "chunk_text":chunk_text,
            "chunk":chunk
        })
    return stats


def get_header_summary(func,imports_func_new,functions,header_dict):
    return "\n\n\n".join([header_dict[f] for f in imports_func_new[functions[func]["file_name"]]])

def get_chains(name, all_ioc):
    chains = [f for f in all_ioc if name in f]
    chains_inv = "\n\n\n, ".join(chains)
    return chains_inv


def analyse_repository(repo_path):
    all_files,functions,imports_func,all_calls,all_funcs_call,call_graph=functions_extraction(repo_path)
    results=analyze_call_graph(call_graph)
    imports_def,body_all,func_body_dict,imports_def_dict,all_final=conditional_calls(functions,imports_func,all_files)
    all_ioc = ["->".join(f) for f in results["chains"]]
    print("[+] Call Chains Created")

    analysis_header = []
    with ThreadPoolExecutor(max_workers=50) as executor:
        future_to_params = {executor.submit(get_init_analysis_header, headr_fil): (headr_fil) for headr_fil in list(set(all_final))}
        for future in as_completed(future_to_params):
            item = future_to_params[future]
            result = future.result()
            analysis_header.append(result)
    
    analysis_header_prop = []
    for anal_head in analysis_header:
        analysis_header_prop.append({"file_name": list(anal_head.keys())[0],
        "analysis_header": list(anal_head.values())[0]})

    print("[+] Headers Analysed")
    head_df = pd.DataFrame(analysis_header_prop)
    head1 = head_df[head_df["analysis_header"].str.contains("NOTDONE")==False]
    head2 = head_df[head_df["analysis_header"].str.contains("NOTDONE")]
    head2["analysis_header"]= ""
    head_df = pd.concat([head1, head2])
    header_dict = dict(zip(head_df["file_name"], head_df["analysis_header"]))
    
    
    imports_func_new = {}
    for imp_func in imports_func.keys():
        finals = [get_full_header(f,all_files) for f in imports_func[imp_func]]
        imports_func_new[imp_func] = [f for f in finals if f!=""]
    
    ioc = [f for f in functions.keys()]
    [functions[f]["file_name"] for f in ioc]
    
    
    tups = [(func_name, func_body_dict[func_name], get_chains(func_name, all_ioc), get_header_summary(func_name,imports_func_new,functions,header_dict)) 
        for func_name in list(functions.keys())]
    
    analysis_all_new = []
    with ThreadPoolExecutor(max_workers=90) as executor:
    
        future_to_params = {executor.submit(get_init_analysis_resp, tup[0], tup[1], tup[2], tup[3]): (tup[0], tup[1], tup[2], tup[3]) for tup in tups}
    
    
                # future_to_item = executor.submit(self.get_valid_fil, root, fil, all_poss)
        for future in as_completed(future_to_params):
            item = future_to_params[future]
    #                 try:
            result = future.result()
            # resp = {top[0]:result}
            analysis_all_new.append(result)
    print("[+] Call Chains Analysed")
            
    from glob import glob
    dones = []
    analysis_all_new = []
    for outp in glob("/analysis/*.txt"):
        with open(outp, "r") as f:
            outp_raw = f.read()
        res = {outp.split(".txt")[0].split("/")[-1]:outp_raw}
        dones.append(outp.split(".txt")[0].split("/")[-1])
        analysis_all_new.append(res)
    return analysis_all_new


#----------------------------------------CODE ANALYSIS IS COMPLETE-----------------------------------

# Define a custom output schema
import instructor
def get_final_analysis(overall_analysis_samp):
    class QueryAgentInputSchema(BaseIOSchema):
        """This is the input analysis of all splits for the Vulnerability Agent."""
        split_analysis: str = Field(..., description="Vulnerability Analysis of all the code splits.")


    class CustomOutputSchema(BaseIOSchema):
        """
        table of analysis with vulnerability details
        """
        output: List[str] = Field(..., description="Vulnerability analysis json file with fields -  Function, Vulnerability, Severity Score, Analysis/Reason of Vulnerability, PoC code")


    # Set up the system prompt
    system_prompt_generator = SystemPromptGenerator(
        background=["You are a code analysis tool that specializes in identifying security vulnerabilities in C/C++ code."],
        steps=[
            "Analyze the analysis of various splits of code",
            "List  functions  in given analysis and list their vulnerabilities . Ignore recursion related vulnerabilities and ignore respective functions",
            "Write very long detailed analysis of vulnerability for that particular functions. Also include full chain of though behind the analysis.",
            "Give Exploitation score (1-10) based on severity. ",
            "Give Detailed exploitation steps. ",
            "Give exploit Proof of Concept (PoC) code in C/C++ or Python"
        ],
        output_instructions=[
            "Return a table with columns - Function, Vulnerability, Severity Score, Analysis/Reason of Vulnerability, PoC code",
            "Give output in form of list of json"
            "Give PoC code in triple quotes"
        ]
    )

    # Initialize the agent
    agent = BaseAgent(
        config=BaseAgentConfig(
            client=instructor.from_openai(client), # Replace with your actual client
            model="gpt-4o",
            system_prompt_generator=system_prompt_generator,
            output_schema=CustomOutputSchema,
            input_schema = QueryAgentInputSchema
        )
    )

    # Use the agent
    user_input = QueryAgentInputSchema(split_analysis = overall_analysis_samp)
    response = agent.run(user_input)
    return response.output

def get_clean(resp):
    all_funcs = []
    for f in resp:
        try:
            funcv = eval(f)
        except:
            strng = f.split("PoC")[0][:-3]+"}"
            funcv = eval(strng)
        all_funcs.append(funcv)
    return pd.DataFrame(all_funcs)


import openai
client = openai.OpenAI(api_key =os.getenv("CLIENT_1_API_KEY"), base_url=os.getenv("CLIENT_1_BASE_URL")) 


client2 = openai.OpenAI(api_key = os.getenv("CLIENT_2_API_KEY"))  # Make sure you've set OPENAI_API_KEY in your environment variables


def get_init_analysis(stat):
    bod = stat["chunk_text"]

    try:
        response = client.chat.completions.create(
            model="deepseek-chat",  # Note: "gpt-4o" seems to be a typo, changed to "gpt-4"gpt-4o-mini
            messages=[
                {"role": "system", "content": "You are a code analysis tool that specializes in identifying security vulnerabilities in C/C++ code."},
                {"role": "user", "content": f"Analyze the following code for vulnerabilities:\n\n{bod}"}
            ]
        )
        resp = response.choices[0].message.content
    except Exception as e:
        resp = "NOTDONE " + str(stat["chunk_index"])
        print(e)
        print("exception occured", stat["chunk_index"])
#     analysis_all.append(resp)
    return resp

# Define a custom output schema
import instructor
def get_final_analysis(overall_analysis_samp):
    class QueryAgentInputSchema(BaseIOSchema):
        """This is the input analysis of all splits for the Vulnerability Agent."""
        split_analysis: str = Field(..., description="Vulnerability Analysis of all the code splits.")


    class CustomOutputSchema(BaseIOSchema):
        """
        table of analysis with vulnerability details
        """
        output: List[str] = Field(..., description="Vulnerability analysis json file with fields -  Function, Vulnerability, Severity Score, Analysis/Reason of Vulnerability, PoC code")


    # Set up the system prompt
    system_prompt_generator = SystemPromptGenerator(
        background=["You are a code analysis tool that specializes in identifying security vulnerabilities in C/C++ code."],
        steps=[
            "Analyze the analysis of various splits of code",
            "List  functions  in given analysis and list their vulnerabilities . Ignore recursion related vulnerabilities and ignore respective functions",
            "Write very long detailed analysis of vulnerability for that particular functions. Also include full chain of though behind the analysis.",
            "Give Exploitation score (1-10) based on severity. ",
            "Give Detailed exploitation steps. ",
            "Give exploit Proof of Concept (PoC) code in C/C++ or Python"
        ],
        output_instructions=[
            "Return a table with columns - Function, Vulnerability, Severity Score, Analysis/Reason of Vulnerability, PoC code",
            "Give output in form of list of json"
            "Give PoC code in triple quotes"
        ]
    )

    # Initialize the agent
    agent = BaseAgent(
        config=BaseAgentConfig(
            client=instructor.from_openai(client2), # Replace with your actual client
            model="gpt-4o",
            system_prompt_generator=system_prompt_generator,
            output_schema=CustomOutputSchema,
            input_schema = QueryAgentInputSchema
        )
    )

    # Use the agent
    user_input = QueryAgentInputSchema(split_analysis = overall_analysis_samp)
    response = agent.run(user_input)
    return response.output


    # out_df1 = pd.DataFrame([eval(f) for f in resp])
def get_clean(resp):
    all_funcs = []
    for f in resp:
        try:
            funcv = eval(f)
        except:
            strng = f.split("PoC")[0][:-3]+"}"
            funcv = eval(strng)
        all_funcs.append(funcv)
    return pd.DataFrame(all_funcs)


def get_vulnerabilities(repo_path):
    all_files,functions,imports_func,all_calls,all_funcs_call,call_graph=functions_extraction(repo_path)
    results=analyze_call_graph(call_graph)
    impor_def,body_all,func_body_dict,imports_def_dict,all_final=conditional_calls(functions,imports_func,all_files)
    chunks = chunk_paragraphs(body_all)
    stats = get_chunk_stats(chunks)
    stats_bad = [g for g in stats if g["tokens"] >55000]
    stats_good = [g for g in stats if g["tokens"] <=55000]
    paras_rem = [f["chunk"] for f in stats_bad]
    paras_flatten = [f for g in paras_rem for f in g]
    chunks_new = chunk_paragraphs_max(paras_flatten)
    analysis_all = []
    with ThreadPoolExecutor(max_workers=90) as executor:
    
        future_to_params = {executor.submit(get_init_analysis, stat): (stat) for stat in stats}
    
    
                # future_to_item = executor.submit(self.get_valid_fil, root, fil, all_poss)
        for future in as_completed(future_to_params):
            item = future_to_params[future]
    #                 try:
            result = future.result()
            analysis_all.append(result)
    rem = [int(f.split(" ")[-1]) for f in analysis_all if "NOTDONE"  in f]
    done = [f for f in analysis_all if "NOTDONE" not in f]
    analysis_all2 = [f for f in analysis_all if "NOTDONE" not in f]
    overall_analysis_samp = "\nSplit n \n______________________________________________\n\n\n\n\n\n".join( analysis_all2)
    all_samps= []
    n = 60
    for i in np.arange(0, len(analysis_all2)+1, n)[1:]:
        print(i-n, i)
        overall_analysis_samp = "\nSplit n \n______________________________________________\n\n\n\n\n\n".join( analysis_all2[i-n:i])
        all_samps.append(overall_analysis_samp)
    resp = get_final_analysis(overall_analysis_samp)
    out_df1 = pd.DataFrame([eval(f) for f in resp])
    analys_all =[]
    dfs= []
    for ana in all_samps:
        resp = get_final_analysis(ana)
    #     out_df1 = pd.DataFrame([eval(f) for f in resp])
    #     dfs.append(out_df1)
        analys_all.append(resp)
    dfs1 =[]
    for resp in analys_all:
        try:
            out_df1 = pd.DataFrame([eval(f) for f in resp])
        except:
            out_df1 = get_clean(resp)
        dfs1.append(out_df1)
    out_df1 = pd.DataFrame([eval(f) for f in resp])
    out_df_final = out_df1.copy()
    out_df_final.to_csv('vulnerabilities.csv')
    return out_df_final
    

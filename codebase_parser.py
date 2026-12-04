import os
import tree_sitter_python
import tree_sitter_javascript
import tree_sitter_java
import tree_sitter_cpp
from tree_sitter import Language, Parser

# 1. Load the languages
LANG_PYTHON = Language(tree_sitter_python.language())
LANG_JS = Language(tree_sitter_javascript.language())
LANG_JAVA = Language(tree_sitter_java.language())
LANG_CPP = Language(tree_sitter_cpp.language())

# 2. Map file extensions to their Parser and specific AST node types
LANGUAGE_CONFIG = {
    '.py': {
        'language': LANG_PYTHON,
        'nodes': ['function_definition', 'class_definition']
    },
    '.js': {
        'language': LANG_JS,
        'nodes': ['function_declaration', 'class_declaration', 'method_definition', 'arrow_function']
    },
    '.jsx': {
        'language': LANG_JS,
        'nodes': ['function_declaration', 'class_declaration', 'method_definition', 'arrow_function']
    },
    '.java': {
        'language': LANG_JAVA,
        'nodes': ['class_declaration', 'method_declaration']
    },
    '.cpp': {
        'language': LANG_CPP,
        'nodes': ['function_definition', 'class_specifier']
    },
    '.h': {
        'language': LANG_CPP,
        'nodes': ['function_definition', 'class_specifier']
    }
}

def extract_python_logic(repo_path: str) -> dict:
    """Extracts the logic of multiple languages in a repo using tree-sitter"""
    extracted_data = {}

    for root, _, files in os.walk(repo_path):
        # Skip common dependency and environment folders
        if any(skip in root for skip in ['.git', '__pycache__', 'venv', 'node_modules', 'build']):
            continue
            
        for file in files:
            ext = os.path.splitext(file)[1].lower()
            
            # Skip files we don't have a configured parser for
            if ext not in LANGUAGE_CONFIG:
                continue

            file_path = os.path.join(root, file)
            relative_path = os.path.relpath(file_path, repo_path)
            
            # Setup the specific parser for this file type
            config = LANGUAGE_CONFIG[ext]
            parser = Parser(config['language'])
            target_nodes = config['nodes']

            try:
                with open(file_path, 'rb') as f:
                    source_code = f.read()
                
                tree = parser.parse(source_code)
                root_node = tree.root_node
                file_logic = []

                # Traverse AST to find the specified nodes
                def traverse(node):
                    if node.type in target_nodes:
                        file_logic.append(node.text.decode('utf-8', errors='replace'))
                        return # Stop traversing deeper inside the function/class to avoid duplicates
                    for child in node.children:
                        traverse(child)
                        
                traverse(root_node)

                if file_logic:
                    extracted_data[relative_path] = file_logic
            except Exception as e:
                print(f"Error parsing {file}: {str(e)}")
                
    return extracted_data


if __name__ == "__main__":
    # Test against whatever repo you have unpacked
    test_repo = os.path.join(os.getcwd(), "candidates", "candidate_01", "repos", "tlawng-raft") 
    
    if os.path.exists(test_repo):
        print(f"--- Extracting AST from {test_repo} ---")
        logic = extract_python_logic(test_repo)
        for filepath, blocks in logic.items():
            print(f"\nFile: {filepath} ({len(blocks)} blocks found)")
            print("---")
            for i, block in enumerate(blocks, 1):
                print(f"Block {i}: {block.split(chr(10))[0]}...")
    else:
        print("Test repo not found. Make sure to run the harness once to unpack repos.")

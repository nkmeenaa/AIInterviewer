import os
import tree_sitter_python
from tree_sitter import Language, Parser


def extract_python_logic(repo_path: str) -> dict:
  """Extracts the logic of a Python file in a repo using tree-sitter"""
  PY_LANGUAGE = Language(tree_sitter_python.language())
  parser = Parser(PY_LANGUAGE)

  extracted_data = {}

  for root,_ , files in os.walk(repo_path):
    if '.git' in root or '__pycache__' in root or 'venv' in root:
      continue
    for file in files:
      if file.endswith('.py'):
        file_path = os.path.join(root, file)
        relative_path = os.path.relpath(file_path, repo_path)

        try:
          with open(file_path,'rb') as f:
            source_code = f.read()
          tree = parser.parse(source_code)
          root_node = tree.root_node
          file_logic = []

        # Traverse AST to find functions and classes
          def traverse(node):
            if node.type in ['function_definition', 'class_definition']:
              file_logic.append(node.text.decode('utf-8'))
              return
            for child in node.children:
              traverse(child)
          traverse(root_node)

          if file_logic:
            extracted_data[relative_path] = file_logic
        except Exception as e:
          print(f"Error parsing file: {str(e)}")
  return extracted_data


if __name__ == "__main__":
  test_repo = os.path.join(os.getcwd(), "candidates", "candidate_03", "repos", "parcel-tracker") # bcz Candidate 03 uses Python for 'parcel-tracker'

  if os.path.exists(test_repo):
    print(f"--- Extracting AST from {test_repo} ---")
    logic = extract_python_logic(test_repo)
    for filepath,blocks in logic.items():
      print(f"\nFile: {filepath} ({len(blocks)} blocks found)")
      print("---")
      for i, block in enumerate(blocks, 1):
        # Print just the first line (signature) of each block to keep it clean
        print(f"Block {i}: {block.split(chr(10))[0]}...")
  else:
        print("Candidate 03 repo not found. Make sure to run harness once to unpack repos, or point to a valid python repo.")
import git
from collections import Counter
from datetime import datetime
import os


def analyze_git_history(repo_path: str) -> dict:
    """ Extract commit history and statistics from a git repository """
    try:
        repo = git.Repo(repo_path)
    except (git.exc.InvalidGitRepositoryError, git.exc.NoSuchPathError):
        return {"error": "Invalid Git repository or path not found."}

    commits_data = []
    author_count = Counter()
    for commit in repo.iter_commits():
        author_name = commit.author.name
        author_count[author_name] += 1

        files_changed = list(commit.stats.files.keys())
        commits_data.append({
            "hash": commit.hexsha,
            "author": author_name,
            "date": datetime.fromtimestamp(commit.committed_date).isoformat(),
            "message": commit.message.strip(),
            "files_changed": files_changed,
        })

    return {
        "total_commits": len(commits_data), 
        "authors": dict(author_count),
        "history": commits_data,
    }
if __name__ == "__main__":
    current_dir = os.getcwd()
    try:
        print(f"Analyzing Git history in directory: {current_dir}")
        results = analyze_git_history(current_dir)

        if "error" in results:
            print(f"Error: {results['error']}")
        else:
            print(f"Total commits: {results['total_commits']}")
            print("Authors Found:")
            for author, count in results["authors"].items():
                print(f"  {author}: {count} commits")
            
            if results["history"]:
                latest = results['history'][0]
                print(f"\nLatest commit by {latest['author']}:")
                print(f" '{latest['message']}' on {latest['date']}")
                
    except Exception as e:
        print(f"An error occurred: {e}")

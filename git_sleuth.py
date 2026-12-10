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
    timestamps = []
    try:
        commit_iter = repo.iter_commits("main")
    except Exception:
        commit_iter = repo.iter_commits()

    for commit in commit_iter:
        author_name = commit.author.name or "unknown"
        author_email = commit.author.email or ""
        author_key = f"{author_name} <{author_email}>" if author_email else author_name
        author_count[author_key] += 1
        timestamps.append(commit.committed_date)

        files_changed = list(commit.stats.files.keys())
        commits_data.append({
            "hash": commit.hexsha,
            "author": author_name,
            "author_email": author_email,
            "date": datetime.fromtimestamp(commit.committed_date).isoformat(),
            "message": commit.message.strip(),
            "files_changed": files_changed,
        })

    total = len(commits_data)
    span_days = 0
    if len(timestamps) >= 2:
        span_days = round((max(timestamps) - min(timestamps)) / 86400.0, 2)
    top_author_share = round(max(author_count.values()) / total, 2) if total and author_count else 0.0

    return {
        "total_commits": total,
        "authors": dict(author_count),
        "span_days": span_days,
        "top_author_share": top_author_share,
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

import subprocess
import sys

def main():
    """Run the Streamlit app"""
    subprocess.run([sys.executable, "-m", "streamlit", "run", "ui/main.py"])

if __name__ == "__main__":
    main()
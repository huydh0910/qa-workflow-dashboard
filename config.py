import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / ".env")


class Config:
    # Jira + Confluence (same auth)
    JIRA_BASE_URL: str = os.getenv("JIRA_BASE_URL", "")
    JIRA_EMAIL: str = os.getenv("JIRA_EMAIL", "")
    JIRA_API_TOKEN: str = os.getenv("JIRA_API_TOKEN", "")

    # Zephyr Scale Cloud
    ZEPHYR_API_TOKEN: str = os.getenv("ZEPHYR_API_TOKEN", "")

    # TeamCity
    TEAMCITY_BASE_URL: str = os.getenv("TEAMCITY_BASE_URL", "")
    TEAMCITY_TOKEN: str = os.getenv("TEAMCITY_TOKEN", "")

    # GitHub
    GITHUB_TOKEN: str = os.getenv("GITHUB_TOKEN", "")
    GITHUB_OWNER: str = os.getenv("GITHUB_OWNER", "")

    # EC2
    EC2_IP: str = os.getenv("EC2_IP", "")
    EC2_EM_IP: str = os.getenv("EC2_EM_IP", "")
    EC2_USER: str = os.getenv("EC2_USER", "ubuntu")
    EC2_SSH_KEY_PATH: str = os.getenv("EC2_SSH_KEY_PATH", "")

    # Anthropic (Claude)
    ANTHROPIC_API_KEY: str = os.getenv("ANTHROPIC_API_KEY", "")

    # Test credentials
    CMS_TEST_USER: str = os.getenv("CMS_TEST_USER", "")
    CMS_TEST_PASSWORD: str = os.getenv("CMS_TEST_PASSWORD", "")
    EM_TEST_USER: str = os.getenv("EM_TEST_USER", "")
    EM_TEST_PASSWORD: str = os.getenv("EM_TEST_PASSWORD", "")
    CRM_API_BASE_URL: str = os.getenv("CRM_API_BASE_URL", "")
    CRM_API_TOKEN: str = os.getenv("CRM_API_TOKEN", "")

    # Local paths
    QA_REPO_PATH: str = os.getenv("QA_REPO_PATH", "")
    HOSTS_FILE: str = r"C:\Windows\System32\drivers\etc\hosts"
    HOSTS_BACKUP: str = "session-hosts-backup.txt"

    # Jira workflow IDs (from workflow.json)
    JIRA_BUG_ISSUE_TYPE_ID: str = "10001"
    JIRA_TRANSITION_IN_PROGRESS: str = "21"
    JIRA_TRANSITION_DONE: str = "31"
    JIRA_TRANSITION_VERIFIED: str = "41"

    @classmethod
    def health(cls) -> dict[str, bool]:
        return {
            "jira":      bool(cls.JIRA_BASE_URL and cls.JIRA_API_TOKEN and cls.JIRA_EMAIL),
            "zephyr":    bool(cls.ZEPHYR_API_TOKEN),
            "teamcity":  bool(cls.TEAMCITY_BASE_URL and cls.TEAMCITY_TOKEN),
            "github":    bool(cls.GITHUB_TOKEN and cls.GITHUB_OWNER),
            "ec2":       bool(cls.EC2_IP and cls.EC2_SSH_KEY_PATH),
            "anthropic": bool(cls.ANTHROPIC_API_KEY),
            "qa_repo":   bool(cls.QA_REPO_PATH and Path(cls.QA_REPO_PATH).exists()),
        }

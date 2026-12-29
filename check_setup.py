#!/usr/bin/env python3
"""
FragDropDetector Setup Validation Script
Checks if all required components are properly configured
"""

import os
import sys
from pathlib import Path

from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parent / 'src'))

from config.store import ENV_PATH, ConfigFileError, ConfigStore, get_credential
from services.notifiers import notifiers_from_env

def print_header():
    print("=" * 70)
    print("FRAGDROPDETECTOR SETUP VALIDATION")
    print("=" * 70)
    print()

def check_reddit_credentials():
    """Check basic Reddit API credentials"""
    print("🔑 Reddit API Credentials")
    print("-" * 30)

    client_id = get_credential('REDDIT_CLIENT_ID')
    client_secret = get_credential('REDDIT_CLIENT_SECRET')

    if not client_id or not client_secret:
        print("❌ Missing Reddit API credentials")
        print("   Add REDDIT_CLIENT_ID and REDDIT_CLIENT_SECRET to .env")
        print("   Get them from https://www.reddit.com/prefs/apps")
        return False

    print(f"✅ Client ID: {client_id[:10]}...")
    print(f"✅ Client Secret: {'*' * len(client_secret)}")
    return True

def check_reddit_authentication():
    """Check Reddit user authentication"""
    print("\n👤 Reddit User Authentication")
    print("-" * 35)

    refresh_token = get_credential('REDDIT_REFRESH_TOKEN')

    if not refresh_token:
        print("❌ Reddit authentication NOT configured")
        print("   Reddit monitoring is DISABLED")
        print("   Run: python generate_token_headless.py")
        print("")
        print("   Impact:")
        print("   • Will miss member-only posts in r/MontagneParfums")
        print("   • Notification links may not work")
        print("   • Incomplete drop detection")
        return False

    # Test the authentication
    try:
        import praw
        client_id = os.getenv('REDDIT_CLIENT_ID')
        client_secret = os.getenv('REDDIT_CLIENT_SECRET')

        reddit = praw.Reddit(
            client_id=client_id,
            client_secret=client_secret,
            refresh_token=refresh_token,
            user_agent="FragDropDetector/1.0"
        )

        user = reddit.user.me()
        print(f"✅ Authenticated as: u/{user.name}")

        # Check r/MontagneParfums access
        try:
            sub = reddit.subreddit("MontagneParfums")
            posts = list(sub.new(limit=1))
            if posts:
                print("✅ Can access r/MontagneParfums posts")
            else:
                print("⚠️  r/MontagneParfums appears empty (may be private)")
        except Exception as e:
            print(f"⚠️  Cannot access r/MontagneParfums: {e}")

        return True

    except Exception as e:
        print(f"❌ Authentication test failed: {e}")
        print("   Your refresh token may have expired")
        print("   Run: python generate_token_headless.py")
        return False

def check_notifications():
    """Check notification services"""
    print("\n📱 Notification Services")
    print("-" * 30)

    configured = notifiers_from_env()
    for name in ('pushover', 'discord', 'email'):
        if name in configured:
            print(f"✅ {name.capitalize()} configured")
        else:
            print(f"⚪ {name.capitalize()} not configured")

    if not configured:
        print("\n❌ No notification services configured!")
        print("   You won't receive any drop alerts")
        print("   Configure at least one service in .env")
        return False

    print(f"\n✅ {len(configured)} notification service(s) configured")
    return True

def check_system_status():
    """Check overall system status"""
    print("\n🖥️  System Status")
    print("-" * 20)

    store = ConfigStore()
    try:
        store.load()
    except ConfigFileError as e:
        print(f"❌ {e}")
        return False
    if store.path.exists():
        print("✅ Configuration file valid")
    else:
        print("⚪ No config.yaml file (will use defaults)")

    return True

def print_summary(reddit_creds, reddit_auth, notifications, system):
    """Print setup summary"""
    print("\n" + "=" * 70)
    print("SETUP SUMMARY")
    print("=" * 70)

    if all([reddit_creds, reddit_auth, notifications, system]):
        print("🎉 SETUP COMPLETE!")
        print("")
        print("✅ Reddit API credentials configured")
        print("✅ Reddit user authentication active")
        print("✅ Notification services configured")
        print("✅ System dependencies available")
        print("")
        print("Your FragDropDetector is ready to monitor drops!")
        print("")
        print("Next steps:")
        print("• Start monitoring: python main.py")
        print("• Start web interface: python web_server.py")
        print("• Access dashboard: http://localhost:8000")

    elif reddit_creds and not reddit_auth and notifications and system:
        print("⚠️  PARTIAL SETUP - Reddit Authentication Missing")
        print("")
        print("✅ Reddit API credentials configured")
        print("❌ Reddit user authentication missing")
        print("✅ Notification services configured")
        print("✅ System dependencies available")
        print("")
        print("CRITICAL: Reddit monitoring is DISABLED!")
        print("")
        print("To enable Reddit monitoring:")
        print("1. SSH with port forwarding: ssh -L 8080:localhost:8080 pi@YOUR_IP")
        print("2. Run: python generate_token_headless.py")
        print("3. Follow browser authentication steps")
        print("")
        print("Stock monitoring will work, but you'll miss Reddit drops!")

    else:
        print("❌ SETUP INCOMPLETE")
        print("")
        print("Missing components:")
        if not reddit_creds:
            print("• Reddit API credentials")
        if not reddit_auth:
            print("• Reddit user authentication")
        if not notifications:
            print("• Notification services")
        if not system:
            print("• System dependencies")
        print("")
        print("Please fix the issues above before running FragDropDetector.")

def main():
    """Main setup check"""
    load_dotenv(ENV_PATH)

    print_header()

    reddit_creds = check_reddit_credentials()
    reddit_auth = check_reddit_authentication()
    notifications = check_notifications()
    system = check_system_status()

    print_summary(reddit_creds, reddit_auth, notifications, system)

if __name__ == "__main__":
    main()

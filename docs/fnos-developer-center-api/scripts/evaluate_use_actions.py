#!/usr/bin/env python3
"""Evaluate use-action coverage without contacting the developer center."""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import sys
from pathlib import Path
from typing import Dict, Iterable, List, Set


SCRIPT_DIR = Path(__file__).resolve().parent
CLI_PATH = SCRIPT_DIR / "fnos_dev_center.py"
USE_ACTIONS_PATH = SCRIPT_DIR.parent / "references" / "use-actions.md"


USE_ACTIONS: Dict[str, List[str]] = {
    "SESSION-01 verify the current session": ["whoami"],
    "APPS-01 list applications": ["apps list"],
    "APPS-02 check app creation eligibility": ["apps creation-check"],
    "APPS-03 get application details": ["apps get"],
    "APPS-04 create an application": ["apps create"],
    "APPS-05 delete an application": ["apps delete"],
    "UPLOAD-01 list upload tasks": ["uploads list"],
    "UPLOAD-02 start an upload task": ["uploads start"],
    "UPLOAD-03 inspect an upload task": ["uploads status"],
    "UPLOAD-04 upload one chunk": ["uploads chunk"],
    "UPLOAD-05 complete an upload task": ["uploads complete"],
    "UPLOAD-06 cancel an upload task": ["uploads cancel"],
    "VERSION-01 get a version": ["versions get"],
    "VERSION-02 create version metadata": ["versions create"],
    "VERSION-03 submit versions for review": ["versions submit"],
    "VERSION-04 publish an approved version": ["versions publish"],
    "VERSION-05 update version settings": ["versions update-settings"],
    "VERSION-06 upload a poster": ["versions upload-poster"],
    "VERSION-07 save poster URLs": ["versions save-posters"],
    "VERSION-08 revert poster changes": ["versions revert-posters"],
    "VERSION-09 withdraw a submitted version": ["versions withdraw"],
    "VERSION-10 unpublish an online version": ["versions unpublish"],
    "VERSION-11 delete a version": ["versions delete"],
    "VERSION-12 upload through the legacy multipart API": ["versions legacy-upload"],
    "HISTORY-01 list published history": ["history list"],
    "HISTORY-02 send an offline verification code": ["history send-offline-code"],
    "HISTORY-03 take versions offline": ["history offline"],
    "REVIEWS-01 list store reviews": ["reviews list"],
    "REVIEWS-02 reply to a review": ["reviews reply"],
    "REVIEWS-03 save review feedback": ["reviews feedback"],
    "QUEUE-01 list the review queue": ["review-queue list"],
    "QUEUE-02 submit a review decision": ["review-queue review"],
    "CERT-01 get certificate state": ["certificate get"],
    "CERT-02 list certificate events": ["certificate events"],
    "CERT-03 issue a certificate from CSR": ["certificate issue"],
    "CERT-04 revoke the certificate": ["certificate revoke"],
    "CERT-05 download the certificate": ["certificate download"],
    "BETA-01 get Beta group data": ["beta get"],
    "BETA-02 add a test device": ["beta add-device"],
    "BETA-03 update a test device": ["beta update-device"],
    "BETA-04 delete a test device": ["beta delete-device"],
    "BETA-05 bind a Beta app": ["beta bind-app"],
    "BETA-06 unbind a Beta app": ["beta unbind-app"],
    "ACCOUNT-01 get account settings": ["account get"],
    "ACCOUNT-02 send an emergency-phone code": ["account send-phone-code"],
    "ACCOUNT-03 change the emergency phone": ["account change-phone"],
    "ACCOUNT-04 send a new-email code": ["account send-email-code"],
    "ACCOUNT-05 change the sign-in email": ["account change-email"],
    "ACCOUNT-06 send a password-change code": ["account send-password-code"],
    "ACCOUNT-07 change the sign-in password": ["account change-password"],
    "AUTH-01 get human-verification config": ["auth config"],
    "AUTH-02 send a developer registration code": ["auth send-register-code"],
    "AUTH-03 send a login verification code": ["auth send-login-code"],
    "AUTH-04 sign in with email and password": ["auth login"],
    "AUTH-05 verify a new-device login": ["auth verify"],
    "AUTH-06 sign out": ["auth logout"],
    "DEVELOPER-01 get developer application config": ["developer config"],
    "DEVELOPER-02 apply for a developer account": ["developer apply"],
    "DEVELOPER-03 inspect activation token info": ["developer activation-info"],
    "DEVELOPER-04 send an activation phone code": ["developer activation-phone-code"],
    "DEVELOPER-05 activate a developer account": ["developer activate"],
    "API-01 call a future console endpoint": ["api"],
    "COMPAT-01 list applications alias": ["list-apps"],
    "COMPAT-02 find an app by package name": ["find-app"],
    "COMPAT-03 create app alias": ["create-app"],
    "COMPAT-04 upload alias": ["upload"],
    "COMPAT-05 resume upload alias": ["resume-upload"],
    "COMPAT-06 submit alias": ["submit"],
    "COMPAT-07 publish alias": ["publish"],
}


MUTATING_COMMANDS: Set[str] = {
    "create-app",
    "upload",
    "resume-upload",
    "submit",
    "publish",
    "apps create",
    "apps delete",
    "uploads start",
    "uploads chunk",
    "uploads complete",
    "uploads cancel",
    "versions create",
    "versions submit",
    "versions update-settings",
    "versions upload-poster",
    "versions save-posters",
    "versions revert-posters",
    "versions publish",
    "versions unpublish",
    "versions withdraw",
    "versions delete",
    "versions legacy-upload",
    "history send-offline-code",
    "history offline",
    "reviews reply",
    "reviews feedback",
    "review-queue review",
    "certificate issue",
    "certificate revoke",
    "beta add-device",
    "beta update-device",
    "beta delete-device",
    "beta bind-app",
    "beta unbind-app",
    "account send-phone-code",
    "account change-phone",
    "account send-email-code",
    "account change-email",
    "account send-password-code",
    "account change-password",
    "auth send-register-code",
    "auth send-login-code",
    "auth login",
    "auth verify",
    "auth logout",
    "developer apply",
    "developer activation-phone-code",
    "developer activate",
}


READ_ONLY_POST_COMMANDS: Set[str] = {
    "developer activation-info",
}


def load_cli():
    spec = importlib.util.spec_from_file_location("fnos_dev_center_eval", CLI_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError("Unable to load {}".format(CLI_PATH))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def command_options(parser, prefix: Iterable[str] = ()) -> Dict[str, Set[str]]:
    import argparse

    prefix = tuple(prefix)
    subparsers = []
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            subparsers.extend(action.choices.items())

    if not subparsers:
        options = {
            option
            for action in parser._actions
            for option in action.option_strings
        }
        return {" ".join(prefix): options}

    commands: Dict[str, Set[str]] = {}
    for name, child in subparsers:
        commands.update(command_options(child, prefix + (name,)))
    return commands


def evaluate() -> Dict[str, object]:
    cli = load_cli()
    commands = command_options(cli.build_parser())
    action_commands = {
        command for action in USE_ACTIONS.values() for command in action
    }
    use_actions_text = USE_ACTIONS_PATH.read_text(encoding="utf-8")
    documented_action_ids = set(
        re.findall(
            r"\b(?:SESSION|APPS|UPLOAD|VERSION|HISTORY|REVIEWS|QUEUE|"
            r"CERT|BETA|ACCOUNT|AUTH|DEVELOPER|API|COMPAT)-\d{2}\b",
            use_actions_text,
        )
    )
    expected_action_ids = {
        action.split(" ", 1)[0] for action in USE_ACTIONS
    }

    missing_from_actions = sorted(set(commands) - action_commands)
    unknown_commands = sorted(action_commands - set(commands))
    missing_from_use_actions_doc = sorted(
        expected_action_ids - documented_action_ids
    )
    unknown_use_action_ids = sorted(
        documented_action_ids - expected_action_ids
    )
    missing_yes = sorted(
        command
        for command in MUTATING_COMMANDS
        if "--yes" not in commands.get(command, set())
    )
    unexpected_yes = sorted(
        command
        for command in READ_ONLY_POST_COMMANDS
        if "--yes" in commands.get(command, set())
    )
    missing_mutations = sorted(MUTATING_COMMANDS - set(commands))
    missing_read_only_posts = sorted(READ_ONLY_POST_COMMANDS - set(commands))

    ok = not any(
        (
            missing_from_actions,
            unknown_commands,
            missing_from_use_actions_doc,
            unknown_use_action_ids,
            missing_yes,
            unexpected_yes,
            missing_mutations,
            missing_read_only_posts,
        )
    )
    return {
        "ok": ok,
        "actions": len(USE_ACTIONS),
        "commands": len(commands),
        "mutating_commands": len(MUTATING_COMMANDS),
        "missing_from_actions": missing_from_actions,
        "unknown_commands": unknown_commands,
        "missing_from_use_actions_doc": missing_from_use_actions_doc,
        "unknown_use_action_ids": unknown_use_action_ids,
        "missing_yes": missing_yes,
        "unexpected_yes": unexpected_yes,
        "missing_mutations": missing_mutations,
        "missing_read_only_posts": missing_read_only_posts,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Evaluate fnOS developer center use-action coverage"
    )
    parser.add_argument(
        "--compact",
        action="store_true",
        help="Print compact JSON instead of indented JSON",
    )
    args = parser.parse_args()
    result = evaluate()
    print(
        json.dumps(
            result,
            ensure_ascii=False,
            indent=None if args.compact else 2,
            separators=(",", ":") if args.compact else None,
        )
    )
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())

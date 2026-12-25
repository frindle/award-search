import asyncio
import json
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional, List

import click
import yaml
import logging

logger = logging.getLogger(__name__)

from .links import programs as _programs
from .awardwallet import load_balances, BalanceSummary, AwardWalletClient


def setup_logging(verbose: bool = False):
    logging.basicConfig(
        stream=sys.stderr,
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s | %(levelname)-8s | %(name)s:%(funcName)s - %(message)s",
        datefmt="%H:%M:%S",
    )


@click.group()
@click.option("--verbose", "-v", is_flag=True, help="Enable verbose logging")
def cli(verbose):
    """Award Search CLI - Search award space across multiple loyalty programs"""
    setup_logging(verbose)


@cli.command()
def list_programs():
    """List all available loyalty programs"""
    programs = _programs()

    click.echo("\nAvailable Programs:")
    click.echo("-" * 50)

    for program_id, config in programs.items():
        click.echo(f"  {program_id:18s} {config['name']} ({config['how']}, terms: {config['terms']})")

    click.echo()


@cli.command()
@click.option("--user-id", help="AwardWallet user ID to query (defaults to configured user)")
@click.option("--airlines-only", is_flag=True, help="Show airline balances only")
@click.option("--json-output", is_flag=True, help="Output as JSON")
def balances(user_id: Optional[str], airlines_only: bool, json_output: bool):
    """Fetch current loyalty program balances from AwardWallet"""
    creds = AwardWalletClient._load_cred()
    configured_user = creds.get("user_id") if creds else None

    api_key = os.environ.get("AWARDWALLET_API_KEY") or (creds.get("api_key") if creds else None)
    effective_user_id = user_id or configured_user

    if not api_key or not effective_user_id:
        click.echo("Error: AwardWallet credentials not configured.", err=True)
        click.echo("Set AWARDWALLET_API_KEY and AWARDWALLET_USER_ID env vars, or create credentials/awardwallet.yml", err=True)
        click.echo("See: https://business.awardwallet.com/profile/api", err=True)
        return

    try:
        client = AwardWalletClient(api_key, effective_user_id)
        summary = client.get_balances()
    except Exception as e:
        click.echo(f"Error fetching balances: {e}", err=True)
        return

    if json_output:
        data = {
            "timestamp": summary.timestamp,
            "user_id": effective_user_id,
            "accounts": [
                {
                    "code": a.code,
                    "name": a.display_name,
                    "kind": a.kind,
                    "balance": a.balance_raw,
                    "balance_formatted": a.balance_formatted,
                    "status": a.status,
                    "account_number": a.account_number,
                }
                for a in summary.accounts
            ]
        }
        click.echo(json.dumps(data, indent=2))
        return

    accounts = summary.airlines() if airlines_only else summary.accounts

    click.echo(f"\n{'='*60}")
    click.echo(f"AwardWallet Balances (user: {effective_user_id[:8]}..., as of {summary.timestamp})")
    click.echo(f"{'='*60}")

    if not accounts:
        click.echo("No accounts found.")
        return

    by_kind: Dict[str, List] = {}
    for account in accounts:
        by_kind.setdefault(account.kind, []).append(account)

    for kind, accs in by_kind.items():
        click.echo(f"\n{kind}:")
        for a in accs:
            status_str = f" | Status: {a.status}" if a.status else ""
            click.echo(f"  {a.display_name:40s} {a.balance_formatted:>15s}{status_str}")

    errors = summary.with_errors()
    if errors:
        click.echo(f"\nAccounts needing attention ({len(errors)}):")
        for a in errors:
            click.echo(f"  {a.display_name}: error code {a.error_code}")


@cli.command()
def version():
    """Show version information"""
    click.echo("Award Search CLI v0.1.0")


if __name__ == "__main__":
    cli()
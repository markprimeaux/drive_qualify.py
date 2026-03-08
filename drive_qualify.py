#!/usr/bin/env python3
"""
drive_qualify.py - HDD/SSD Qualification Script
Runs SMART diagnostics across multiple drives and generates a qualification report.
Requires: smartmontools (sudo apt install smartmontools / sudo yum install smartmontools)
Usage: sudo python3 drive_qualify.py /dev/sda /dev/sdb /dev/sdc
"""

import subprocess
import json
import csv
import sys
import logging
from datetime import datetime
from dataclasses import dataclass, fields

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s %(levelname)s %(message)s'
)
logger = logging.getLogger(__name__)


@dataclass
class DriveResult:
    device: str
    model: str
    serial: str
    firmware: str
    capacity_gb: float
    rpm: str
    smart_passed: bool
    reallocated_sectors: int
    power_on_hours: int
    temperature_c: int
    overall: str


def run_smartctl(device: str) -> dict:
    """Run smartctl and return parsed JSON output."""
    result = subprocess.run(
        ['smartctl', '-j', '-a', device],
        capture_output=True,
        text=True
    )
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError:
        logger.error(f"{device}: Failed to parse smartctl output")
        return {}


def qualify_drive(device: str) -> DriveResult:
    """Qualify a single drive and return a DriveResult."""
    logger.info(f"Qualifying {device}...")
    data = run_smartctl(device)

    if not data:
        return DriveResult(
            device=device, model='ERROR', serial='ERROR',
            firmware='ERROR', capacity_gb=0.0, rpm='ERROR',
            smart_passed=False, reallocated_sectors=-1,
            power_on_hours=-1, temperature_c=-1, overall='FAIL'
        )

    # Parse SMART attributes table into a dict keyed by attribute ID
    attrs = {}
    for attr in data.get('ata_smart_attributes', {}).get('table', []):
        attrs[attr['id']] = attr

    smart_passed = data.get('smart_status', {}).get('passed', False)
    reallocated = attrs.get(5, {}).get('raw', {}).get('value', 0)
    power_on_hours = attrs.get(9, {}).get('raw', {}).get('value', 0)
    temperature = attrs.get(194, {}).get('value', attrs.get(190, {}).get('value', -1))
    capacity_bytes = data.get('user_capacity', {}).get('bytes', 0)
    rotation = data.get('rotation_rate', 0)
    rpm = str(rotation) if rotation else 'SSD'

    # Fail conditions beyond SMART status
    fail_reasons = []
    if not smart_passed:
        fail_reasons.append('SMART_FAIL')
    if reallocated > 0:
        fail_reasons.append(f'REALLOCATED_SECTORS={reallocated}')
    if temperature > 55:
        fail_reasons.append(f'HIGH_TEMP={temperature}C')

    overall = 'FAIL: ' + ', '.join(fail_reasons) if fail_reasons else 'PASS'

    return DriveResult(
        device=device,
        model=data.get('model_name', 'unknown'),
        serial=data.get('serial_number', 'unknown'),
        firmware=data.get('firmware_version', 'unknown'),
        capacity_gb=round(capacity_bytes / 1e9, 1),
        rpm=rpm,
        smart_passed=smart_passed,
        reallocated_sectors=reallocated,
        power_on_hours=power_on_hours,
        temperature_c=temperature,
        overall=overall
    )


def write_report(results: list, output_file: str):
    """Write qualification results to a CSV report."""
    fieldnames = [f.name for f in fields(DriveResult)]
    with open(output_file, 'w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for result in results:
            writer.writerow(result.__dict__)
    logger.info(f"Report written to {output_file}")


def main():
    if len(sys.argv) < 2:
        print("Usage: sudo python3 drive_qualify.py /dev/sda [/dev/sdb ...]")
        sys.exit(1)

    devices = sys.argv[1:]
    results = [qualify_drive(dev) for dev in devices]

    # Print summary to terminal
    print(f"\n{'='*70}")
    print(f"DRIVE QUALIFICATION REPORT — {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"{'='*70}")
    for r in results:
        print(f"{r.device:<12} {r.model:<25} SN:{r.serial:<20} "
              f"{r.capacity_gb}GB  {r.rpm:>5}RPM  "
              f"Temp:{r.temperature_c}C  {r.overall}")
    print(f"{'='*70}")

    passed = sum(1 for r in results if r.overall == 'PASS')
    print(f"\nResult: {passed}/{len(results)} drives passed qualification\n")

    # Write CSV report
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    write_report(results, f"drive_qual_{timestamp}.csv")

    # Exit with error if any drive failed
    sys.exit(0 if passed == len(results) else 1)


if __name__ == '__main__':
    main()

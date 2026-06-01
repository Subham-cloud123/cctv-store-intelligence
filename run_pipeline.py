"""
scripts/run_pipeline.py — CLI to process a CCTV video file through the pipeline.
Usage: python scripts/run_pipeline.py --video path/to/video.mp4 --camera-id cam_01
"""
import asyncio
import sys
from pathlib import Path

import typer
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn, TimeElapsedColumn

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from pipeline.video_processor import VideoProcessor
from utils.logger import setup_logging, get_logger
from utils.db import init_db

setup_logging()
log = get_logger(__name__)
app = typer.Typer(help="Purplle Store Intelligence — Pipeline CLI")
console = Console()


@app.command()
def process(
    video: Path = typer.Option(..., help="Path to CCTV video file"),
    camera_id: str = typer.Option("cam_01", help="Camera identifier"),
    show_progress: bool = typer.Option(True, help="Show progress bar"),
) -> None:
    """Process a video file through the full detection + tracking pipeline."""

    if not video.exists():
        console.print(f"[red]Error:[/red] Video file not found: {video}")
        raise typer.Exit(1)

    console.print(f"\n[bold purple]Purplle Store Intelligence[/bold purple]")
    console.print(f"[dim]Processing:[/dim] {video.name}")
    console.print(f"[dim]Camera ID:[/dim]  {camera_id}\n")

    asyncio.run(_run(video, camera_id))


async def _run(video: Path, camera_id: str) -> None:
    await init_db()

    processor = VideoProcessor(camera_id=camera_id)
    console.print("[green]Pipeline initialised. Processing video...[/green]\n")

    try:
        await processor.process_video_file(str(video))
        console.print(
            f"\n[bold green]✓ Done.[/bold green] "
            f"Processed video for camera [cyan]{camera_id}[/cyan]."
        )
    except KeyboardInterrupt:
        processor.stop()
        console.print("\n[yellow]Interrupted — flushing remaining tracks...[/yellow]")
    except Exception as exc:
        console.print(f"\n[red]Pipeline error:[/red] {exc}")
        log.exception("pipeline.failed")
        raise


@app.command()
def demo() -> None:
    """Run the pipeline with synthetic demo events (no video needed)."""
    console.print("\n[bold purple]Running demo mode — injecting synthetic events[/bold purple]\n")
    asyncio.run(_run_demo())


async def _run_demo() -> None:
    """Generate synthetic events to populate the dashboard without real video."""
    import random
    import time
    from datetime import datetime
    from events.schema import (
        PersonEnteredEvent, PersonExitedEvent, ZoneTransitionEvent,
        ZoneName, AnomalyEvent, AnomalyType, Severity
    )
    from events.publisher import publish_event

    zones = [z for z in ZoneName if z not in (ZoneName.UNKNOWN,)]
    track_counter = 1

    console.print("[dim]Publishing 50 synthetic events to Redis Stream...[/dim]")

    for i in range(50):
        tid = f"T{track_counter:04d}"
        camera = f"cam_0{random.randint(1,4)}"
        zone   = random.choice(zones)

        event = PersonEnteredEvent(camera_id=camera, track_id=tid, zone=zone)
        await publish_event(event)

        if random.random() > 0.4:
            to_zone = random.choice(zones)
            ev2 = ZoneTransitionEvent(
                camera_id=camera, track_id=tid,
                from_zone=zone, to_zone=to_zone,
                time_in_from_zone_seconds=random.uniform(30, 300)
            )
            await publish_event(ev2)

        dwell = random.uniform(60, 600)
        ev3 = PersonExitedEvent(
            camera_id=camera, track_id=tid,
            dwell_total_seconds=dwell,
            zones_visited=[zone.value],
        )
        await publish_event(ev3)
        track_counter += 1
        await asyncio.sleep(0.02)

    # Add a couple of anomalies
    for atype, sev, z in [
        (AnomalyType.CROWD_BUILDUP, Severity.HIGH, ZoneName.CHECKOUT),
        (AnomalyType.QUEUE_LONG,    Severity.MEDIUM, ZoneName.CHECKOUT),
    ]:
        anom = AnomalyEvent(
            camera_id="cam_04",
            zone=z,
            anomaly_type=atype,
            severity=sev,
            description=f"Demo anomaly: {atype.value} at {z.value}",
        )
        await publish_event(anom)

    console.print(f"[green]✓ Published {track_counter - 1} person lifecycles + 2 anomalies.[/green]")
    console.print("[dim]Open the dashboard at http://localhost:8501 to see results.[/dim]")


if __name__ == "__main__":
    app()

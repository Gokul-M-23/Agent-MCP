# Meeting Room Booking Assistant

An AI-powered meeting room booking assistant built in Python using **NVIDIA NIM** (`nvidia/nemotron-3.5-lightning-30b-a3b`) and the **Model Context Protocol (MCP)** over `stdio`. Employees can check availability, book rooms, get alternative room suggestions, and cancel bookings in plain English without double-booking.

## Architecture

| Component      | File            | Role                                                                                                                                                  |
| -------------- | --------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------- |
| **MCP Server** | `mcp_server.py` | Owns room inventory and booking state, enforces all scheduling rules, and exposes tools over `stdio` via `FastMCP` (`mcp<2`).                         |
| **MCP Client** | `mcp_client.py` | Launches `mcp_server.py` over `stdio`, converts MCP tools into NVIDIA NIM / OpenAI function-calling schemas, executes tool calls, and closes cleanly. |
| **Agent Loop** | `agent.py`      | Runs a `Think → Act → Observe` loop (`MAX_STEPS = 8`) using `AsyncOpenAI` pointed at NVIDIA NIM, loading `NVIDIA_API_KEY` from `.env`.                |

## Available Rooms

| Room Name       | Capacity | Floor | Amenities                  |
| --------------- | -------- | ----- | -------------------------- |
| **Narmada**     | 2        | 1     | Phone Booth                |
| **Kaveri**      | 4        | 2     | Whiteboard                 |
| **Nilgiri**     | 6        | 2     | TV, Whiteboard             |
| **Godavari**    | 10       | 3     | Projector, Video Conf      |
| **Brahmaputra** | 16       | 4     | Projector, Video Conf, Mic |

## MCP Tools

| Tool                   | Description                                                                                                   |
| ---------------------- | ------------------------------------------------------------------------------------------------------------- |
| `list_rooms`           | Lists all meeting rooms with capacity, floor, and amenities.                                                  |
| `check_availability`   | Verifies whether a specific room is free and fits the attendee count for a given date and time range.         |
| `find_available_rooms` | Finds all free rooms that accommodate the requested attendee count for a given slot.                          |
| `book_room`            | Books a room after validating all scheduling, capacity, and conflict rules; returns a `BK-XXXXXX` booking ID. |
| `cancel_booking`       | Cancels an existing booking only if the requesting `employee_id` matches the booking owner.                   |

## Booking Rules

- **Operating Hours**: Monday to Friday, `09:00` to `19:00` only.

- **Time Increments & Duration**: Times must be in 30-minute steps (`:00` or `:30`), lasting between **30 minutes** and **3 hours**.

- **No Double-Booking**: Overlapping bookings in the same room are rejected. Back-to-back bookings are allowed (e.g., `10:00–11:00` does not block `11:00–12:00`).

- **Capacity**: Attendee count must be at least 1 and must not exceed the room's capacity.

- **Booking Window**: Bookings must be in the future and at most **30 days** from today.

- **Ownership**: Only the employee who created a booking can cancel it.

- **Rejections**: Any rule violation returns `isError: true` with a clear reason and suggested next step.

## Setup

### 1. Install Dependencies

```
pip install "mcp<2" openai python-dotenv
```

### 2. Configure `.env`

Create a `.env` file in the project root:

```
NVIDIA_API_KEY=nvapi-your-key
```

### 3. Project Structure

```
Agent-MCP/
├── .env
├── mcp_server.py
├── mcp_client.py
├── agent.py
└── README.md
```

## Usage

Start the assistant (it automatically launches `mcp_server.py` in the background):

```
python agent.py
```

### Example Prompts

- _"List all available meeting rooms."_

- _"Book Nilgiri tomorrow from 10:00 to 11:00 for 4 people. My employee ID is EMP-104."_

- _"Can I book Kaveri on Friday from 14:00 to 15:30 for 8 people?"_ (Suggests larger free rooms.)

- _"Cancel booking BK-A1B2C3 for employee EMP-104."_

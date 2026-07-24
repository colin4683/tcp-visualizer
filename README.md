# TCP Visualizer

This project demonstrates a simplified TCP-like reliable transfer protocol.
It includes a fixed sender window, sequence numbers, cumulative acknowledgments, one retransmission timer for the oldest unacknowledged packet, and optional fast retransmit.
The Tkinter interface shows data packets and ACKs moving through an unreliable simulated channel.

## Run the application

```text
python main.py
```

Tkinter is included with standard Python installations, so the application does not require a separate UI package.

## Project structure

* `main.py` is the application entry point and launches Tkinter.
* `ui.py` creates the controls, canvas visualization, event log, and statistics panel.
* `simulation.py` owns virtual time and connects the sender, receiver, and channel.
* `protocol.py` implements packet models and the sender, receiver, and channel behavior.

## Application flow

The following sequence describes how the major parts of the program work together.

1. `main.py` calls `launch()` in `ui.py`.
2. `launch()` creates the Tkinter root window and starts Tkinter's event loop.
3. The user enters simulation settings and presses Start.
4. The UI validates the fields and creates a `SimulationConfig`.
5. The UI creates a `Simulation` from that configuration.
6. The simulation creates a fresh `Sender`, `Receiver`, and `Channel`.
7. The sender fills its initial window with data packets.
8. The simulation passes those packets to the channel.
9. Tkinter repeatedly calls the UI tick function.
10. Each tick advances virtual simulation time and processes packets, ACKs, and timeouts.
11. The UI redraws the canvas from the updated simulation state.
12. The process continues until a cumulative ACK covers every data packet.

The UI does not implement any protocol rules itself.
It controls playback and renders the current state.
The sender, receiver, channel, and simulation controller contain the actual protocol behavior.

## Virtual time and ticks

The simulation uses virtual milliseconds rather than reading the computer clock for protocol decisions.
Virtual time makes results deterministic and allows Pause and Step to work without changing protocol behavior.

Tkinter schedules `_tick()` with `root.after(...)`.
The default tick interval is `50` milliseconds.
Each automatic callback advances virtual time by `50` milliseconds.

The controls affect ticks as follows:

* Start begins scheduling automatic ticks.
* Pause cancels the next scheduled callback, so virtual time stops.
* Step advances virtual time by exactly one tick without starting continuous playback.
* Reset cancels the callback and discards all sender, receiver, channel, timing, log, and statistics state.

Inside each simulation tick, actions occur in this order:

1. Virtual time advances.
2. The channel returns every packet and ACK whose arrival time has been reached.
3. Data packets are processed by the receiver.
4. ACKs produced by the receiver are placed back into the channel.
5. Returning ACKs are processed by the sender.
6. Newly opened sender window positions are filled.
7. Fast retransmissions returned by ACK processing are placed into the channel.
8. The sender checks the one retransmission timer.
9. A timeout retransmission is placed into the channel when the deadline has expired.
10. The UI reads the new state and redraws the canvas.

Deliveries are processed before timeout checks at the same timestamp.
This prevents an ACK arriving exactly on the deadline from causing an unnecessary retransmission.

## Sender behavior

The sender maintains two important sequence values.

* `base` is the oldest unacknowledged sequence number.
* `next_sequence_number` is the next new packet that has never been sent.

The active sender window covers sequence numbers from `base` through `base + window_size - 1`.
The sender creates new packets until that window is full or all configured packets have been created.

When cumulative ACK `n` arrives, every sequence number below `n` is considered acknowledged.
The sender moves `base` to `n`, clears the acknowledged packets, restarts the timer for the new oldest outstanding packet, and fills newly available window positions.

The sender uses only one timer.
That timer always represents the oldest unacknowledged packet at `base`.
When the timer expires, the sender retransmits that packet and restarts the timer.

## Receiver behavior

The receiver stores the next sequence number it expects.
It delivers a packet only when its sequence number exactly matches that value.

After an in-order delivery, the receiver increments its expected sequence number.
It then sends a cumulative ACK containing the new expected number.

This simplified receiver does not buffer out-of-order packets.
An out-of-order or duplicate packet is discarded.
The receiver still responds with its current expected number, which creates a duplicate ACK.

For example, if packet `2` is missing and packets `3`, `4`, and `5` arrive, the receiver discards them and sends ACK `2` after each arrival.

## Cumulative ACK behavior

An ACK number represents the next sequence number the receiver needs.

* ACK `1` confirms packet `0`.
* ACK `3` confirms packets `0`, `1`, and `2`.
* ACK `5` confirms packets `0` through `4`.

A later cumulative ACK can recover from an earlier ACK loss.
For example, losing ACK `3` does not matter if ACK `5` later reaches the sender.

## Fast retransmit

The Fast retransmit checkbox enables or disables fast retransmit before or during a run.

When the sender receives an ACK equal to its current `base`, it counts that ACK as a duplicate.
After three duplicate ACKs, the sender retransmits the packet at `base` without waiting for its timeout.
Only one fast retransmission is allowed for a particular base value.
A new cumulative ACK advances the base and resets the duplicate ACK counter.

Fast retransmission is shown as an orange packet labeled `FAST n`.
Timeout retransmission is shown as an orange packet labeled `RTX n`.
The sender panel displays the current duplicate ACK count and whether fast retransmit is on.

Fast retransmit requires enough later packets to reach the receiver and produce three duplicate ACKs.
A very small window may not place enough later packets in flight, so timeout recovery can still be necessary.

## Channel delay and deterministic loss

The channel applies the configured propagation delay separately to every data packet and ACK.
A packet enters the in-flight queue with an arrival time equal to the current virtual time plus the propagation delay.
Its marker position is calculated from the portion of that delay that has elapsed.

The Lose data and Lose ACKs fields accept comma-separated numbers such as `2,5`.
Each configured data sequence number or ACK number is dropped only on its first matching transmission.
This first-attempt-only behavior ensures a later retransmission can recover the transfer.

Data loss and ACK loss produce different protocol effects.
A lost data packet never reaches the receiver, so later out-of-order packets produce duplicate ACKs.
A lost ACK does not remove data from the receiver, and a later cumulative ACK may acknowledge the same data.

## Visualization

The canvas is redrawn after each tick from current simulation state.
Rendering never changes sender, receiver, or channel behavior.

The visualization uses these states:

* Blue markers represent original data packets in flight.
* Purple markers represent cumulative ACKs in flight.
* Red markers and crosses represent configured losses.
* Orange `FAST` markers represent fast retransmissions.
* Orange `RTX` markers represent timeout retransmissions.
* Green sender cells represent acknowledged packets.
* Blue sender cells represent outstanding original packets.
* Orange sender cells represent outstanding retransmissions.
* Gray sender cells represent unsent packets.
* Gold borders identify sequence numbers inside the active sender window.

The event log combines sender, receiver, and channel messages in processing order.
The statistics panel separately counts total retransmissions, fast retransmissions, and timeout retransmissions.

## Example loss flow

Assume packet `2` is configured to be lost and fast retransmit is enabled.

1. The sender transmits packet `2` with other packets in its window.
2. The channel drops the first transmission of packet `2`.
3. The receiver receives later sequence numbers while still expecting packet `2`.
4. The receiver discards those out-of-order packets and repeatedly sends ACK `2`.
5. The sender counts the duplicate ACKs.
6. The third duplicate ACK causes packet `2` to be retransmitted immediately.
7. The channel allows the retransmission because packet `2` has already consumed its configured loss.
8. The receiver accepts packet `2` and advances its cumulative ACK.

If fast retransmit is disabled or fewer than three duplicate ACKs arrive, the sender waits for the timer to expire instead.

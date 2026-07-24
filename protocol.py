"""Core protocol models for the sender, receiver, and unreliable channel."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Packet:
    """Represent one immutable data segment or acknowledgment in the simulation."""

    packet_type: str
    sequence_number: int | None = None
    acknowledgment_number: int | None = None
    is_retransmission: bool = False
    retransmission_reason: str | None = None


@dataclass(frozen=True)
class InFlightPacket:
    """Store a packet with the simulated time when the channel should deliver it."""

    packet: Packet
    arrival_time: int
    order: int


class Sender:
    """Manage the sliding window, cumulative ACKs, and retransmissions."""

    def __init__(
        self,
        total_packets: int,
        window_size: int,
        timeout_interval: int,
        fast_retransmit_enabled: bool = False,
    ) -> None:
        """Initialize sender configuration and empty transfer state."""
        if total_packets <= 0:
            raise ValueError("total_packets must be greater than zero")
        if window_size <= 0:
            raise ValueError("window_size must be greater than zero")
        if timeout_interval <= 0:
            raise ValueError("timeout_interval must be greater than zero")

        self.total_packets = total_packets
        self.window_size = window_size
        self.timeout_interval = timeout_interval
        self.fast_retransmit_enabled = fast_retransmit_enabled

        self.base = 0
        self.next_sequence_number = 0
        self.unacknowledged_packets: dict[int, Packet] = {}
        self.timer_deadline: int | None = None
        self.duplicate_ack_count = 0
        self.fast_retransmitted_base: int | None = None
        self.event_log: list[str] = []

    @property
    def transfer_complete(self) -> bool:
        """Return whether a cumulative ACK has covered every data packet."""
        return self.base == self.total_packets

    def send_available(self, current_time: int) -> list[Packet]:
        """Create new packets until the fixed sender window is full."""
        sent_packets: list[Packet] = []

        # The base marks the left edge of the window, so base plus the window
        # size is the first sequence number that is not currently allowed.
        while (
            self.next_sequence_number < self.base + self.window_size
            and self.next_sequence_number < self.total_packets
        ):
            packet = Packet(
                packet_type="DATA",
                sequence_number=self.next_sequence_number,
            )
            self.unacknowledged_packets[packet.sequence_number] = packet
            sent_packets.append(packet)
            self.event_log.append(
                f"t={current_time}: packet {packet.sequence_number} sent"
            )
            self.next_sequence_number += 1

        if sent_packets and self.timer_deadline is None:
            # TCP uses one timer for the oldest outstanding packet.
            self._start_timer(current_time)

        return sent_packets

    def receive_ack(self, acknowledgment_number: int, current_time: int) -> list[Packet]:
        """Process one ACK and return any new or retransmitted packets to send."""
        if acknowledgment_number < 0:
            raise ValueError("acknowledgment_number cannot be negative")
        if acknowledgment_number > self.next_sequence_number:
            raise ValueError("cannot acknowledge a packet that has not been sent")

        if acknowledgment_number < self.base:
            # An ACK below the base describes data that was already acknowledged.
            self.event_log.append(
                f"t={current_time}: stale ACK {acknowledgment_number} ignored"
            )
            return []

        if acknowledgment_number == self.base:
            # Repeating the current base means the receiver is still waiting for the same missing packet.
            self.duplicate_ack_count += 1
            self.event_log.append(
                f"t={current_time}: duplicate ACK {acknowledgment_number} received "
                f"({self.duplicate_ack_count}/3)"
            )
            if (
                self.fast_retransmit_enabled
                and self.duplicate_ack_count >= 3
                and self.fast_retransmitted_base != self.base
            ):
                # Only fast retransmit once for a base, even if more duplicate ACKs arrive before the window advances.
                retransmission = self._retransmit_oldest(
                    current_time,
                    reason="fast",
                )
                if retransmission is not None:
                    self.fast_retransmitted_base = self.base
                    return [retransmission]
            return []

        # A cumulative ACK covers every sequence number below its value.
        for sequence_number in list(self.unacknowledged_packets):
            if sequence_number < acknowledgment_number:
                del self.unacknowledged_packets[sequence_number]

        self.base = acknowledgment_number
        # Advancing the window starts a new duplicate ACK episode.
        self.duplicate_ack_count = 0
        self.fast_retransmitted_base = None
        self.event_log.append(
            f"t={current_time}: ACK {acknowledgment_number} received; "
            f"window base moved to {self.base}"
        )

        if self.unacknowledged_packets:
            # The oldest outstanding packet changed, so its timer starts now.
            self._start_timer(current_time)
        else:
            self.timer_deadline = None

        newly_sent = self.send_available(current_time)

        if self.unacknowledged_packets and self.timer_deadline is None:
            self._start_timer(current_time)

        return newly_sent

    def check_timeout(self, current_time: int) -> Packet | None:
        """Retransmit the oldest outstanding packet when its deadline expires."""
        if self.timer_deadline is None or current_time < self.timer_deadline:
            return None

        return self._retransmit_oldest(current_time, reason="timeout")

    def _start_timer(self, current_time: int) -> None:
        """Set the single retransmission deadline using simulation time."""
        self.timer_deadline = current_time + self.timeout_interval

    def _retransmit_oldest(
        self,
        current_time: int,
        reason: str,
    ) -> Packet | None:
        """Build a retransmission for the base packet and restart its timer."""
        oldest_packet = self.unacknowledged_packets.get(self.base)
        if oldest_packet is None:
            self.timer_deadline = None
            return None

        retransmission = Packet(
            packet_type="DATA",
            sequence_number=oldest_packet.sequence_number,
            is_retransmission=True,
            retransmission_reason=reason,
        )
        self.unacknowledged_packets[self.base] = retransmission

        if reason == "fast":
            self.event_log.append(
                f"t={current_time}: three duplicate ACKs received; "
                f"fast retransmit packet {self.base}"
            )
        else:
            self.event_log.append(
                f"t={current_time}: timeout for packet {self.base}; "
                "packet retransmitted"
            )

        self._start_timer(current_time)
        return retransmission


class Receiver:
    """Deliver only in-order data and respond with cumulative ACKs."""

    def __init__(self) -> None:
        """Initialize the receiver to expect sequence number zero."""
        self.expected_sequence_number = 0
        self.delivered_packets: list[int] = []
        self.event_log: list[str] = []

    def receive_packet(self, packet: Packet, current_time: int) -> Packet:
        """Process a data packet and return an ACK for the next expected number."""
        if packet.packet_type != "DATA" or packet.sequence_number is None:
            raise ValueError("receiver can only process data packets")

        sequence_number = packet.sequence_number

        if sequence_number == self.expected_sequence_number:
            # Only the exact next packet is delivered to the simulated application layer.
            self.delivered_packets.append(sequence_number)
            self.expected_sequence_number += 1
            self.event_log.append(
                f"t={current_time}: packet {sequence_number} delivered; "
                f"next expected packet is {self.expected_sequence_number}"
            )
        elif sequence_number > self.expected_sequence_number:
            # This simplified receiver does not buffer out-of-order packets.
            self.event_log.append(
                f"t={current_time}: out-of-order packet {sequence_number} discarded"
            )
        else:
            self.event_log.append(
                f"t={current_time}: duplicate packet {sequence_number} discarded"
            )

        # The ACK value always names the next packet the receiver needs.
        acknowledgment = Packet(
            packet_type="ACK",
            acknowledgment_number=self.expected_sequence_number,
        )
        self.event_log.append(
            f"t={current_time}: ACK {self.expected_sequence_number} sent"
        )
        return acknowledgment


class Channel:
    """Apply deterministic loss and fixed delay to data packets and ACKs."""

    def __init__(
        self,
        propagation_delay: int,
        lost_data_packets: set[int] | None = None,
        lost_acknowledgments: set[int] | None = None,
    ) -> None:
        """Initialize channel delay, loss rules, and the in-flight queue."""
        if propagation_delay < 0:
            raise ValueError("propagation_delay cannot be negative")

        self.propagation_delay = propagation_delay
        self.lost_data_packets = set(lost_data_packets or set())
        self.lost_acknowledgments = set(lost_acknowledgments or set())
        self.data_packets_lost: set[int] = set()
        self.acknowledgments_lost: set[int] = set()
        self.in_flight_packets: list[InFlightPacket] = []
        self.event_log: list[str] = []
        self._next_order = 0

    def send(self, packet: Packet, current_time: int) -> bool:
        """Drop a configured first attempt or schedule the packet for delivery."""
        if packet.packet_type == "DATA":
            if packet.sequence_number is None:
                raise ValueError("data packet requires a sequence number")

            sequence_number = packet.sequence_number

            # Each configured data sequence is dropped only once, which lets a later retransmission recover the transfer.
            if (
                sequence_number in self.lost_data_packets
                and sequence_number not in self.data_packets_lost
            ):
                self.data_packets_lost.add(sequence_number)
                self.event_log.append(
                    f"t={current_time}: data packet {sequence_number} lost"
                )
                return False

            packet_name = f"data packet {sequence_number}"
        elif packet.packet_type == "ACK":
            if packet.acknowledgment_number is None:
                raise ValueError("ACK packet requires an acknowledgment number")

            acknowledgment_number = packet.acknowledgment_number

            # ACK loss follows the same first-match-only rule as data loss.
            if (
                acknowledgment_number in self.lost_acknowledgments
                and acknowledgment_number not in self.acknowledgments_lost
            ):
                self.acknowledgments_lost.add(acknowledgment_number)
                self.event_log.append(
                    f"t={current_time}: ACK {acknowledgment_number} lost"
                )
                return False

            packet_name = f"ACK {acknowledgment_number}"
        else:
            raise ValueError(f"unsupported packet type: {packet.packet_type}")

        # Packets remain visible in the UI while waiting for this arrival time.
        arrival_time = current_time + self.propagation_delay
        self.in_flight_packets.append(
            InFlightPacket(
                packet=packet,
                arrival_time=arrival_time,
                order=self._next_order,
            )
        )
        self._next_order += 1
        self.event_log.append(
            f"t={current_time}: {packet_name} entered channel; "
            f"arrival scheduled for t={arrival_time}"
        )
        return True

    def deliver_ready(self, current_time: int) -> list[Packet]:
        """Remove and return every in-flight packet whose delay has elapsed."""

        ready = sorted(
            (
                in_flight
                for in_flight in self.in_flight_packets
                if in_flight.arrival_time <= current_time
            ),
            key=lambda in_flight: (in_flight.arrival_time, in_flight.order),
        )
        ready_orders = {in_flight.order for in_flight in ready}
        self.in_flight_packets = [
            in_flight
            for in_flight in self.in_flight_packets
            if in_flight.order not in ready_orders
        ]

        delivered_packets: list[Packet] = []
        for in_flight in ready:
            packet = in_flight.packet
            delivered_packets.append(packet)
            if packet.packet_type == "DATA":
                packet_name = f"data packet {packet.sequence_number}"
            else:
                packet_name = f"ACK {packet.acknowledgment_number}"
            self.event_log.append(f"t={current_time}: {packet_name} delivered")

        return delivered_packets

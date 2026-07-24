"""Simulation controller that connects protocol state to the Tkinter clock."""

from dataclasses import dataclass

from protocol import Channel, Packet, Receiver, Sender


@dataclass(frozen=True)
class SimulationConfig:
    """Hold one validated set of user-selected simulation settings."""

    total_packets: int = 8
    window_size: int = 4
    propagation_delay: int = 800
    timeout_interval: int = 2500
    lost_data_packets: frozenset[int] = frozenset()
    lost_acknowledgments: frozenset[int] = frozenset()
    fast_retransmit_enabled: bool = False

    def validate(self) -> None:
        """Reject settings that the protocol or visualization cannot represent."""
        if not 1 <= self.total_packets <= 30:
            raise ValueError("Total packets must be between 1 and 30.")
        if not 1 <= self.window_size <= self.total_packets:
            raise ValueError("Window size must be between 1 and total packets.")
        if self.propagation_delay <= 0:
            raise ValueError("Propagation delay must be greater than zero.")
        if self.timeout_interval <= 0:
            raise ValueError("Timeout interval must be greater than zero.")
        invalid_data = self.lost_data_packets - set(range(self.total_packets))
        if invalid_data:
            raise ValueError("Lost data packet numbers must be within the packet range.")
        if any(number < 0 for number in self.lost_acknowledgments):
            raise ValueError("Lost ACK numbers cannot be negative.")


@dataclass(frozen=True)
class LossMarker:
    """Remember a loss long enough for the UI to draw a temporary red marker."""

    packet: Packet
    lost_at: int


def parse_number_set(value: str, field_name: str) -> frozenset[int]:
    """Convert a comma-separated UI field into a unique set of integers."""
    if not value.strip():
        return frozenset()

    try:
        numbers = frozenset(int(item.strip()) for item in value.split(","))
    except ValueError as error:
        raise ValueError(f"{field_name} must be comma-separated whole numbers.") from error

    if any(number < 0 for number in numbers):
        raise ValueError(f"{field_name} cannot contain negative numbers.")
    return numbers


class Simulation:
    """Coordinate the sender, receiver, channel, statistics, and event history."""

    def __init__(self, config: SimulationConfig) -> None:
        """Create fresh protocol components from a validated configuration."""
        config.validate()
        self.config = config
        self.sender = Sender(
            total_packets=config.total_packets,
            window_size=config.window_size,
            timeout_interval=config.timeout_interval,
            fast_retransmit_enabled=config.fast_retransmit_enabled,
        )
        self.receiver = Receiver()
        self.channel = Channel(
            propagation_delay=config.propagation_delay,
            lost_data_packets=set(config.lost_data_packets),
            lost_acknowledgments=set(config.lost_acknowledgments),
        )
        self.current_time = 0
        self.events: list[str] = []
        self.loss_markers: list[LossMarker] = []
        self.data_transmissions = 0
        self.acknowledgment_transmissions = 0
        self.retransmissions = 0
        self.timeout_retransmissions = 0
        self.fast_retransmissions = 0
        self.started = False
        self._completion_logged = False
        self._sender_log_index = 0
        self._receiver_log_index = 0
        self._channel_log_index = 0

    @property
    def complete(self) -> bool:
        """Expose sender completion as the completion state of the whole run."""
        return self.sender.transfer_complete

    def start(self) -> None:
        """Fill the initial sender window and place those packets on the channel."""
        if self.started:
            return
        self.started = True
        packets = self.sender.send_available(self.current_time)
        self._collect_sender_events()
        for packet in packets:
            self._transmit(packet)

    def advance(self, milliseconds: int) -> None:
        """Advance virtual time and process every protocol action now due."""
        if milliseconds <= 0:
            raise ValueError("Simulation step must be greater than zero.")
        if not self.started:
            self.start()
        if self.complete:
            return

        # This is virtual time controlled by the UI, not the computer clock.
        self.current_time += milliseconds

        # Deliveries are handled before timeout checks at the same timestamp.
        # This prevents an ACK arriving on its deadline from causing a false retransmission.
        for packet in self.channel.deliver_ready(self.current_time):
            self._collect_channel_events()
            if packet.packet_type == "DATA":
                # Data flows channel to receiver, then the generated ACK goes back through the same channel.
                acknowledgment = self.receiver.receive_packet(packet, self.current_time)
                self._collect_receiver_events()
                self._transmit(acknowledgment)
            else:
                # ACKs flow channel to sender, which may open window space or return a fast retransmission.
                if packet.acknowledgment_number is None:
                    raise ValueError("ACK packet is missing its acknowledgment number")
                new_packets = self.sender.receive_ack(
                    packet.acknowledgment_number,
                    self.current_time,
                )
                self._collect_sender_events()
                for new_packet in new_packets:
                    self._transmit(new_packet)

        # The sender's one timer is checked once after all due deliveries.
        retransmission = self.sender.check_timeout(self.current_time)
        self._collect_sender_events()
        if retransmission is not None:
            self._transmit(retransmission)

        if self.complete and not self._completion_logged:
            self.events.append(
                f"t={self.current_time}: transfer complete; "
                f"{len(self.receiver.delivered_packets)} packets delivered"
            )
            self._completion_logged = True

    def set_fast_retransmit(self, enabled: bool) -> None:
        """Apply a checkbox change to the active sender and record the change."""
        self.sender.fast_retransmit_enabled = enabled
        state = "enabled" if enabled else "disabled"
        self.events.append(f"t={self.current_time}: fast retransmit {state}")

    def _transmit(self, packet: Packet) -> None:
        """Count a transmission, send it through the channel, and track loss."""
        if packet.packet_type == "DATA":
            self.data_transmissions += 1
            if packet.is_retransmission:
                self.retransmissions += 1
                if packet.retransmission_reason == "fast":
                    self.fast_retransmissions += 1
                else:
                    self.timeout_retransmissions += 1
        else:
            self.acknowledgment_transmissions += 1

        accepted = self.channel.send(packet, self.current_time)
        self._collect_channel_events()
        if not accepted:
            self.loss_markers.append(LossMarker(packet, self.current_time))

    def _collect_sender_events(self) -> None:
        """Copy only new sender messages into the unified UI event stream."""
        new_events = self.sender.event_log[self._sender_log_index :]
        self.events.extend(new_events)
        self._sender_log_index = len(self.sender.event_log)

    def _collect_receiver_events(self) -> None:
        """Copy only new receiver messages into the unified UI event stream."""
        new_events = self.receiver.event_log[self._receiver_log_index :]
        self.events.extend(new_events)
        self._receiver_log_index = len(self.receiver.event_log)

    def _collect_channel_events(self) -> None:
        """Copy only new channel messages into the unified UI event stream."""
        new_events = self.channel.event_log[self._channel_log_index :]
        self.events.extend(new_events)
        self._channel_log_index = len(self.channel.event_log)

// The connection to the organisation's peer.
//
// A restarted peer can come back at another address. The channel only knows the old one until it
// has looked the name up again, which it does while it tries the old one. A call made at that
// moment fails if the old address is refused before the lookup answers. So every read and
// endorsement first waits for a connection. Nothing is ever sent twice.
import * as grpc from '@grpc/grpc-js';

// How long a call waits for a connection before it is refused.
const CONNECT_WAIT_MS = 3000;

export function openPeer(endpoint: string, credentials: grpc.ChannelCredentials, options: grpc.ChannelOptions = {}) {
    const client = new grpc.Client(endpoint, credentials, {
        // The peer is on the local network, so never send the connection through a web proxy.
        'grpc.enable_http_proxy': 0,
        // gRPC's own values let it try an unreachable peer only every two minutes in the end, and
        // look a name up only every 30 s. Either would outlast the wait above.
        'grpc.max_reconnect_backoff_ms': 1000,
        'grpc.dns_min_time_between_resolutions_ms': 1000,
        ...options,
    });
    const connected = () => new Promise<void>((done, fail) =>
        client.waitForReady(Date.now() + CONNECT_WAIT_MS, error => error ? fail(error) : done()));
    return { client, connected };
}

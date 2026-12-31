import Foundation
@main struct PeerBridgeMain {
    static func main() throws {
        let args=CommandLine.arguments
        guard (3...4).contains(args.count),args[1].count==32,args[1].allSatisfy({$0.isHexDigit}),let port=UInt16(args[2]),port>0 else {exit(2)}
        let parent=getppid()
        let monitor=Timer.scheduledTimer(withTimeInterval:2,repeats:true) { _ in
            if getppid() != parent { exit(0) }
        }
        let restricted = args.count == 4
        let routes = Set((restricted ? args[3] : "wifi,bluetooth").components(separatedBy:","))
        guard !routes.isEmpty, routes.isSubset(of:["wifi","bluetooth"]) else {exit(2)}
        var wifi:WiFiRelay?
        var bluetooth:BluetoothRelay?
        if routes.contains("wifi") {
            let parameters=WiFiRelay.wirelessParameters()
            if restricted {parameters.requiredInterfaceType = .wifi}
            wifi=try WiFiRelay(serverID:args[1],upstreamPort:port,serverParameters:parameters)
            wifi?.start()
        }
        if routes.contains("bluetooth") {
            bluetooth=try BluetoothRelay(serverID:args[1],upstreamPort:port)
            bluetooth?.start()
        }
        RunLoop.main.run();withExtendedLifetime((wifi,bluetooth,monitor)) {}
    }
}

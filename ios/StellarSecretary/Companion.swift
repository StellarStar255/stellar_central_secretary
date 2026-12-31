import SwiftUI
import Network
import Security
import CryptoKit
import PhotosUI
import AVFoundation

func pairingDiagnostic(_ stage: String, error: Error? = nil) {
    #if DEBUG
    let details = error.map { " domain=\(($0 as NSError).domain) code=\(($0 as NSError).code)" } ?? ""
    let line = "STELLAR_PAIRING " + stage + details + "\n"
    print(line, terminator: "")
    // Only stage names and numeric errors; never URLs, invitation codes or credentials.
    if let folder = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask).first {
        let file = folder.appendingPathComponent("pairing-diagnostic.log")
        var log = (try? Data(contentsOf: file)) ?? Data()
        if log.count > 64_000 { log = Data() }
        log.append(Data(line.utf8));try? log.write(to: file, options: [.atomic, .completeFileProtectionUntilFirstUserAuthentication])
    }
    #endif
}

struct Draft: Codable, Identifiable {
    var id = UUID().uuidString
    var serverID: String
    var fingerprint: String? = nil
    var text: String
    var filename: String?
    var data: String?
    var created = ISO8601DateFormatter().string(from: Date())
    var attachmentBatch: [ChatAttachment]? = nil
    var lastError: String? = nil
}
struct ModelPrivacy {
    let destination: String
    let model: String
    let fingerprint: String
    let approved: Bool
    let summaryApproved: Bool?
    let desktopAutoSummary: Bool

    init(_ value: [String: Any]) {
        destination = value["destination"] as? String ?? ""
        model = value["model"] as? String ?? ""
        fingerprint = value["fingerprint"] as? String ?? ""
        approved = value["approved"] as? Bool == true
        summaryApproved = value["summary_approved"] as? Bool
        desktopAutoSummary = value["desktop_auto_summary"] as? Bool == true
    }
}

class PinnedSession: NSObject, URLSessionTaskDelegate, @unchecked Sendable {
    func urlSession(_ session:URLSession, task:URLSessionTask, willPerformHTTPRedirection response:HTTPURLResponse,
                    newRequest request:URLRequest, completionHandler:@escaping (URLRequest?) -> Void) {
        completionHandler(nil)
    }

    let fingerprint: String
    init(_ fingerprint: String) { self.fingerprint = fingerprint.lowercased() }
    func urlSession(_ session: URLSession, didReceive challenge: URLAuthenticationChallenge, completionHandler: @escaping (URLSession.AuthChallengeDisposition, URLCredential?) -> Void) {
        pairingDiagnostic("tls-challenge")
        guard challenge.protectionSpace.authenticationMethod == NSURLAuthenticationMethodServerTrust,
              let trust = challenge.protectionSpace.serverTrust,
              let certificate = (SecTrustCopyCertificateChain(trust) as? [SecCertificate])?.first else { completionHandler(.cancelAuthenticationChallenge, nil); return }
        let data = SecCertificateCopyData(certificate) as Data
        let actual = SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined()
        guard actual == fingerprint else { completionHandler(.cancelAuthenticationChallenge, nil); return }
        pairingDiagnostic("tls-pin-matched")
        completionHandler(.useCredential, URLCredential(trust: trust))
    }
}
private final class RouteProbe: PinnedSession, @unchecked Sendable {
    private let lock=NSLock()
    private var measured:DownloadScore?
    func urlSession(_ session:URLSession,task:URLSessionTask,didFinishCollecting metrics:URLSessionTaskMetrics) {
        guard let transaction=metrics.transactionMetrics.last,let first=transaction.responseStartDate,
              let end=transaction.responseEndDate else {return}
        lock.lock();defer {lock.unlock()}
        measured=DownloadScore(latency:max(0,first.timeIntervalSince(metrics.taskInterval.start)),
                                rate:32768/max(0.001,end.timeIntervalSince(first)))
    }
    func score(duration:Double)->DownloadScore {
        lock.lock();defer {lock.unlock()}
        return measured ?? DownloadScore(latency:duration,rate:32768/max(0.001,duration))
    }
}

private final class AttachmentSendProgress: PinnedSession, @unchecked Sendable {
    let report: @Sendable (Int64, Int64) -> Void
    init(fingerprint: String, report: @escaping @Sendable (Int64, Int64) -> Void) {
        self.report = report
        super.init(fingerprint)
    }
    func urlSession(_ session: URLSession, task: URLSessionTask, didSendBodyData bytesSent: Int64,
                    totalBytesSent: Int64, totalBytesExpectedToSend: Int64) {
        if totalBytesExpectedToSend > 0 { report(totalBytesSent,totalBytesExpectedToSend) }
    }
}

// A dedicated pinned download reports bytes and supports cancellation without
// invalidating the session used by library queries or editing.
private final class AttachmentTransfer: PinnedSession, URLSessionDataDelegate, @unchecked Sendable {
    private let lock=NSLock()
    private var continuation:CheckedContinuation<URL,Error>?
    private var task:URLSessionDataTask?
    private var transferSession:URLSession?
    private var cancelled=false
    private let destination:URL
    private let originalSize:Int64?
    private let progress:@Sendable(Int64,Int64)->Void
    private var handle:FileHandle?
    private var count:Int64=0
    private var total:Int64=0
    private var tag:String?
    private var failure:Error?
    private let maySwitch:Bool
    private var window=Date()
    private var windowBytes:Int64=0
    init(pin:String,destination:URL,originalSize:Int64?,maySwitch:Bool,progress:@escaping @Sendable(Int64,Int64)->Void) {
        self.originalSize=originalSize
        self.destination=destination;self.progress=progress;self.maySwitch=maySwitch;super.init(pin)
    }
    private var validator:URL {destination.deletingLastPathComponent().appendingPathComponent("resume-"+destination.lastPathComponent)}
    func run(_ request:URLRequest) async throws -> URL {
        var request=request
        if let bytes=try? destination.resourceValues(forKeys:[.fileSizeKey]).fileSize,bytes>0,
           let etag=try? String(contentsOf:validator,encoding:.utf8),etag.hasPrefix("\""),etag.hasSuffix("\""),
           let originalSize,Int64(bytes)<originalSize {
            count=Int64(bytes);tag=etag
            request.setValue("bytes=\(bytes)-",forHTTPHeaderField:"Range")
            request.setValue(etag,forHTTPHeaderField:"If-Range")
        }
        let prepared=request
        return try await withTaskCancellationHandler(operation:{try await withCheckedThrowingContinuation {continuation in
            self.lock.lock()
            if self.cancelled {self.lock.unlock();continuation.resume(throwing:CancellationError());return}
            self.continuation=continuation
            let config=URLSessionConfiguration.ephemeral;config.connectionProxyDictionary=[:];config.timeoutIntervalForResource=900
            let session=URLSession(configuration:config,delegate:self,delegateQueue:nil)
            self.transferSession=session;let task=session.dataTask(with:prepared);self.task=task
            self.lock.unlock();task.resume()
        }},onCancel:{self.lock.lock();self.cancelled=true;let task=self.task;self.lock.unlock();task?.cancel()})
    }
    func urlSession(_ session:URLSession,dataTask:URLSessionDataTask,didReceive response:URLResponse,
                    completionHandler:@escaping (URLSession.ResponseDisposition)->Void) {
        do {
            guard let http=response as? HTTPURLResponse else {throw URLError(.badServerResponse)}
            let etag=http.value(forHTTPHeaderField:"ETag")
            total=try AttachmentRead.responseSize(http,offset:count,tag:tag,expected:originalSize)
            if http.statusCode==200 {
                count=0
                try? FileManager.default.removeItem(at:validator)
                try Data().write(to:destination,options:.completeFileProtectionUntilFirstUserAuthentication)
                if let etag {try etag.write(to:validator,atomically:true,encoding:.utf8)}
            }
            handle=try FileHandle(forWritingTo:destination)
            try handle?.seek(toOffset:UInt64(count))
            progress(count,total)
            window=Date()
            completionHandler(.allow)
        } catch {failure=error;completionHandler(.cancel)}
    }
    func urlSession(_ session:URLSession,dataTask:URLSessionDataTask,didReceive data:Data) {
        do {
            guard let handle,count+Int64(data.count)<=total else {throw URLError(.badServerResponse)}
            try handle.write(contentsOf:data)
            count+=Int64(data.count);windowBytes+=Int64(data.count)
            progress(count,total)
            let elapsed=Date().timeIntervalSince(window)
            if maySwitch && elapsed>4 {
                if Double(windowBytes)/elapsed<32768 && total-count>65536 {throw URLError(.timedOut)}
                windowBytes=0;window=Date()
            }
        } catch {failure=error;dataTask.cancel()}
    }
    func urlSession(_ session:URLSession,task:URLSessionTask,didCompleteWithError error:Error?) {
        lock.lock();let continuation=self.continuation;self.continuation=nil;transferSession=nil;self.task=nil;lock.unlock()
        defer {session.finishTasksAndInvalidate()}
        do {
            try handle?.close()
            if let error=failure ?? error {throw error}
            let length=(try FileManager.default.attributesOfItem(atPath:destination.path)[.size] as? NSNumber)?.int64Value
            guard handle != nil,count==total,length==total else {
                pairingDiagnostic("download-length-mismatch")
                throw URLError(.networkConnectionLost)
            }
            continuation?.resume(returning:destination)
        } catch {pairingDiagnostic("download-failed",error:error);continuation?.resume(throwing:error)}
    }
}
struct RecordAppendKey: Hashable {
    let workspace: String
    let record: String
}

struct RecordAppend {
    let requestID = UUID().uuidString
    let name: String
    var data: Data?
    var attempt: UUID?
    var sent: Int64 = 0
    var total: Int64 = 0
    var failure = ""
    var result: [String:Any]?
}

@MainActor final class Companion: NSObject, ObservableObject, NetServiceBrowserDelegate, NetServiceDelegate {
    @Published private(set) var paired: PairedMac?
    @Published private(set) var computers = PairedComputers()
    @Published private(set) var deviceGeneration = UUID()
    @Published private var activeWrites = 0
    @Published var captureEditor = CaptureEditor()
    @Published var chatInput = ""
    @Published var chatFiles: [ChatAttachment] = []
    @Published private(set) var chatAttachmentsAvailable = false
    @Published private(set) var multiAttachmentsAvailable = false
    private var captureEditors: [String:CaptureEditor] = [:]
    private var chatInputs: [String:String] = [:]
    private var chatDraftFiles: [String:[ChatAttachment]] = [:]
    private var credentialStoreAvailable = true
    var canChangeComputer: Bool { credentialStoreAvailable && !pairingInFlight && !flushing && !chatSubmitting && activeWrites == 0 }
    var currentDrafts: [Draft] { drafts.filter { $0.serverID == paired?.info.server_id && $0.fingerprint == paired?.info.fingerprint } }
    var workspaceID: String { paired?.id ?? "unpaired" }
    private let storageFolder: URL
    @Published var online = false
    @Published private(set) var privacySupported = false
    @Published var showPrivacy = false
    @Published var status = "连接你的 Mac"
    @Published var error = ""
    @Published var code = ""
    @Published var waiting = false
    @Published var records: [Record] = []
    @Published var libraryQuery = ""
    @Published var libraryRefreshing = false
    @Published var libraryUpdatedAt: Date?
    @Published var libraryMessage = ""
    private var libraryCache: LibraryCache?
    private var libraryTask: Task<Void, Never>?
    private var libraryRequestQuery: String?
    private var libraryGeneration = UUID()
    private var libraryCacheURL: URL {
        cacheURL("library", serverID: libraryCache?.serverID ?? "", fingerprint: libraryCache?.fingerprint ?? "")
    }
    @Published var selectedTab="archive"
    @Published var chatThreads:[ChatThread]=[]
    @Published var selectedChatID=""
    @Published var chatSnapshot:ChatSnapshot?
    @Published var pendingChatMessages:[PendingChatMessage]=[]
    @Published var chatNotice=""
    @Published var chatSubmitting=false
    @Published private(set) var sendingChatID: String?
    @Published private(set) var chatUploadTransport: String?
    @Published private(set) var chatRetryAfter: [String:Date] = [:]
    @Published private(set) var captureRetryAfter: [String:Date] = [:]
    @Published private(set) var uploadProgress: [String:UploadProgress] = [:]
    private var binaryUploads = false
    private var uploadProgressAvailable = false
    @Published var chatStage=""
    @Published var chatPartial=""
    private var partialMessageID=""
    private var partialOffset=0
    private var chatCache:ChatCache?
    private var chatListSyncing=false
    private var chatFetchingID:String?
    private var chatCacheURL:URL {
        cacheURL("chat", serverID:chatCache?.serverID ?? "", fingerprint:chatCache?.fingerprint ?? "")
    }
    private let chatQueueURL:URL
    @Published var answer = ""
    @Published var sources: [Record] = []
    @Published var drafts: [Draft] = []
    @Published private(set) var captureReceipts: [CaptureReceipt] = []
    @Published private(set) var captureUploadTransport: String?
    @Published private(set) var sendingDraftID: String?
    @Published private(set) var captureStatusAvailable = false
    private var reuseActiveChat = false
    private var captureRevision = 0
    private var captureWorkspace = ""
    @Published var busy = false
    private let browser = NetServiceBrowser()
    private var services: [NetService] = []
    private var session: URLSession?
    private var candidate: PairedMac?
    private var flushing = false
    private var discovering = false
    private var connecting = false
    private var connectionTask: Task<Void, Never>?
    private var connectionGeneration = UUID()
    private var resumePolicy = ConnectionResumePolicy()
    private let pathMonitor = NWPathMonitor()
    private var receivedInitialPath = false
    private var smartDesktop:String?
    private var syncedRelay:String?
    private var routeScores:[String:DownloadScore]=[:]
    private var routeEpoch=UUID()
    @Published private(set) var downloadRoute=""
    @Published private(set) var downloadRate:Double=0
    @Published private(set) var downloadETA:Int?
    private func routeName(_ endpoint:String,_ pair:PairedMac,_ relay:String?)->String {
        if endpoint==relay {return "下载中继"}
        if PairInfo.isTailscale(endpoint) {return "Tailscale"}
        if endpoint.hasPrefix("https://127.0.0.1:") {return pair.transport=="bluetooth" && endpoint==sessionEndpoint ? "蓝牙中继":"附近 Wi-Fi 中继"}
        return "网络直连"
    }

    private func bestDownloads(_ pair:PairedMac,_ relay:String?,_ size:Int64) async -> [String] {
        let main=sessionEndpoint
        let epoch=routeEpoch
        pairingDiagnostic("route-ranking")
        var candidates=[main]
        if let relay,PairInfo.isTailscale(main) {candidates.append(relay)}
        let direct=pair.info.connectionURLs.filter { !($0.hasPrefix("https://127.")) }
        if let local=direct.first(where:PairInfo.privateLAN) {candidates.append(local)}
        if let tail=direct.first(where:PairInfo.isTailscale) {candidates.append(tail)}
        if let cached=routeScores.first(where:{$0.key.hasPrefix("https://127.") && $0.value.fresh && $0.value.rate>0}) {
            candidates.append(cached.key)
        } else if let wifi=wifiRelay, pair.info.permits("wifi"),pair.transport != "wifi",
           let address=try? await wifi.verifiedEndpoint(fingerprint:pair.info.fingerprint,timeout:0.25) {
            candidates.append(address)
        }
        var seen=Set<String>()
        candidates=candidates.filter {!$0.isEmpty && seen.insert($0).inserted}
        guard candidates.count>1,epoch==routeEpoch,paired?.info.company_routes==nil else {pairingDiagnostic("route-single");return [main]}
        let pending=candidates.filter {routeScores[$0]?.fresh != true}
        if !pending.isEmpty {
            let pin=pair.info.fingerprint
            let credential=pair.credential
            await withTaskGroup(of:(String,DownloadScore?).self) { group in
                for endpoint in pending {
                    group.addTask {
                        guard let url=URL(string:endpoint+"/transfer/probe") else {return (endpoint,nil)}
                        var request=URLRequest(url:url,cachePolicy:.reloadIgnoringLocalCacheData,timeoutInterval:1.6)
                        request.setValue("Bearer "+credential,forHTTPHeaderField:"Authorization")
                        let start=ProcessInfo.processInfo.systemUptime
                        do {
                            let meter=RouteProbe(pin)
                            let config=URLSessionConfiguration.ephemeral
                            config.connectionProxyDictionary=[:]
                            config.timeoutIntervalForResource=2
                            let session=URLSession(configuration:config,delegate:meter,delegateQueue:nil)
                            defer {session.invalidateAndCancel()}
                            let (data,response)=try await session.data(for:request)
                            guard (response as? HTTPURLResponse)?.statusCode==200,data.count==32768 else {return (endpoint,nil)}
                            let duration=ProcessInfo.processInfo.systemUptime-start
                            return (endpoint,meter.score(duration:duration))
                        } catch {pairingDiagnostic("route-probe-failed",error:error);return (endpoint,nil)}
                    }
                }
                for await (address,score) in group where epoch==routeEpoch {
                    routeScores[address]=score ?? .unavailable
                }
            }
        }
        if epoch != routeEpoch {return [sessionEndpoint]}
        let viable=candidates.filter { $0==main || (routeScores[$0]?.rate ?? 0)>0 }
        return viable.sorted { (routeScores[$0]?.cost(size) ?? .infinity) < (routeScores[$1]?.cost(size) ?? .infinity) }
    }

    private var routeRefreshPending = false
    private var inBackground = false

    deinit { pathMonitor.cancel() }

    private func networkChanged() async {
        routeScores.removeAll();routeEpoch=UUID()
        guard receivedInitialPath else { receivedInitialPath=true;return }
        guard let pair=paired, pair.info.connectionURLs.contains(where:PairInfo.isTailscale) else { return }
        routeRefreshPending=true
        await connect()
    }
    private var mayRetryConnection = false
    private var discoveredURLs: [String] = []
    private var keepUploadWiFiUntil = Date.distantPast
    private var nextDirectProbe = Date.distantPast
    private var sessionEndpoint = ""
    private var wifiRelay: WiFiRelay?
    private var bluetoothRelay: BluetoothRelay?
    private var relayServerID = ""
    @Published private(set) var pairingInFlight = false
    private var pairingCancelled = false
    private let queueURL: URL
    override init() {
        let folder = FileManager.default.urls(for:.applicationSupportDirectory,in:.userDomainMask)[0]
        try? FileManager.default.createDirectory(at:folder,withIntermediateDirectories:true)
        queueURL = folder.appendingPathComponent("outbox.json")
        storageFolder=folder
        chatQueueURL=folder.appendingPathComponent("chat-outbox.json")
        super.init()
        do {computers = try CredentialStore.load();paired = computers.selected}
        catch {credentialStoreAvailable=false;self.error = "无法读取已保存的电脑，请解锁手机后重新打开 App"}
        if let data = try? Data(contentsOf:queueURL) { drafts = (try? JSONDecoder().decode([Draft].self,from:data)) ?? [] }
        if let data=try? Data(contentsOf:chatQueueURL) {pendingChatMessages=(try? JSONDecoder().decode([PendingChatMessage].self,from:data)) ?? []}
        // Legacy captures belonged to the original selected computer and pin.
        if let pair=paired {
            drafts = drafts.map { draft in
                var value=draft
                if value.serverID==pair.info.server_id && value.fingerprint==nil {value.fingerprint=pair.info.fingerprint}
                return value
            }
            try? persist(drafts)
            migrateCaches(pair)
        }
        pathMonitor.pathUpdateHandler = { [weak self] path in
            guard path.status == .satisfied else { return }
            Task { @MainActor in await self?.networkChanged() }
        }
        pathMonitor.start(queue:DispatchQueue(label:"StellarSecretary.network"))
        browser.delegate = self
        if let pair = paired { configure(pair);status = "正在连接 \(pair.displayName)…";discover() }
        #if DEBUG
        let arguments=ProcessInfo.processInfo.arguments
        if let pair=paired,let i=arguments.firstIndex(of:"--diagnose-wifi") {
            for raw in arguments.dropFirst(i+1).prefix(2) {
                guard let url=URL(string:raw),url.scheme=="https",let host=url.host else {continue}
                Task {
                    let label=host.contains(":") ? "ipv6" : "ipv4"
                    let stage="lan-diagnostic-"+label
                    do {
                        try await PairingNetworkProbe(url:url,timeout:7,wifiOnly:true).check()
                        pairingDiagnostic(stage+"-tcp-ready")
                        _=try await PairingTLSProbe.verified(raw,fingerprint:pair.info.fingerprint,timeout:5)
                        pairingDiagnostic(stage+"-tls-verified")
                        let result=try await request("/chats",using:pair,timeout:5,endpoint:raw)
                        if result["conversations"] is [[String:Any]] {pairingDiagnostic(stage+"-chats-verified")}
                    } catch {pairingDiagnostic(stage+"-failed",error:error)}
                }
            }
        }
        #endif
    }
    private func cacheURL(_ kind:String, serverID:String, fingerprint:String) -> URL {
        storageFolder.appendingPathComponent(kind+"-"+PairedMac.identity(serverID:serverID,fingerprint:fingerprint)+".json")
    }
    private func migrateCaches(_ pair:PairedMac) {
        let library=cacheURL("library",serverID:pair.info.server_id,fingerprint:pair.info.fingerprint)
        let chat=cacheURL("chat",serverID:pair.info.server_id,fingerprint:pair.info.fingerprint)
        if !FileManager.default.fileExists(atPath:library.path) {
            let legacy=LibraryCache.load(from:storageFolder.appendingPathComponent("library-cache.json"),serverID:pair.info.server_id,fingerprint:pair.info.fingerprint)
            try? legacy.save(to:library)
        }
        if !FileManager.default.fileExists(atPath:chat.path) {
            let legacy=ChatCache.load(storageFolder.appendingPathComponent("chat-cache.json"),serverID:pair.info.server_id,fingerprint:pair.info.fingerprint)
            try? legacy.save(chat)
        }
    }
    private func remember(_ pair:PairedMac) throws {
        var next=computers;next.remember(pair)
        try CredentialStore.save(next);computers=next
    }
    private func saveInputs() {
        if let pair=paired {
            captureEditors[pair.id]=captureEditor
            chatInputs[pair.id+":"+selectedChatID]=chatInput
            chatDraftFiles[pair.id+":"+selectedChatID]=chatFiles
        }
    }
    private func activateComputer(_ pair:PairedMac?) {
        routeRefreshPending=false
        saveInputs();deviceGeneration=UUID();paired=pair
        binaryUploads = false
        privacySupported = false
        captureStatusAvailable = false
        reuseActiveChat = false
        chatAttachmentsAvailable = false;multiAttachmentsAvailable=false;chatFiles=[]
        captureWorkspace = "";captureReceipts = [];captureRevision += 1
        rebuildConnectionTransport()
        candidate=nil;waiting=false;code="";mayRetryConnection=false
        libraryCache=nil;records=[];libraryQuery="";libraryUpdatedAt=nil;libraryMessage=""
        chatCache=nil;chatThreads=[];selectedChatID="";chatSnapshot=nil;chatPartial="";chatStage="";chatNotice=""
        chatFetchingID=nil;chatListSyncing=false;answer="";sources=[];error=""
        captureEditor=pair.flatMap {captureEditors[$0.id]} ?? CaptureEditor();chatInput=""
        if let pair {
            configure(pair);status="正在连接 \(pair.displayName)…";discover()
        } else {status="请选择电脑或添加新电脑"}
    }
    func selectComputer(_ id:String) async {
        guard canChangeComputer else {error="正在提交内容，请完成后再切换电脑";return}
        guard let pair=computers.computers.first(where:{$0.id==id}) else {return}
        if paired?.id==id {await connect();return}
        do {
            var next=computers;next.selectedID=id;try CredentialStore.save(next);computers=next
            activateComputer(pair);await connect()
        } catch {self.error="无法保存电脑选择，请稍后重试"}
    }
    func setSearchGroup(_ id: String, name: String) throws {
        var next = computers
        guard let index = next.computers.firstIndex(where: { $0.id == id }) else { return }
        let value = name.trimmingCharacters(in: .whitespacesAndNewlines)
        next.computers[index].searchGroup = value.isEmpty ? nil : value
        try CredentialStore.save(next)
        computers = next
        if paired?.id == id { paired = next.computers[index] }
    }
    func renameComputer(_ id:String, name:String) {
        var next=computers
        guard let index=next.computers.firstIndex(where:{$0.id==id}) else {return}
        let name=String(name.trimmingCharacters(in:.whitespacesAndNewlines).prefix(80))
        next.computers[index].nickname=name.isEmpty ? nil:name
        do {
            try CredentialStore.save(next);computers=next
            if paired?.id==id {paired=next.computers[index];status=online ? "已连接 · \(paired!.displayName)":"正在连接 \(paired!.displayName)…"}
        } catch {self.error="无法保存电脑备注"}
    }
    func moveComputers(from offsets: IndexSet, to destination: Int) {
        guard credentialStoreAvailable else {return}
        var next = computers
        next.move(from: offsets, to: destination)
        do {
            try CredentialStore.save(next)
            computers = next
        } catch {self.error = "无法保存电脑顺序，请稍后重试"}
    }
    func removeComputer(_ id:String) {
        guard canChangeComputer else {error="正在提交内容，请完成后再移除电脑";return}
        do {
            var next=computers;next.remove(id);try CredentialStore.save(next);computers=next
            UserDefaults.standard.removeObject(forKey:"downloadRelay."+id)
            UserDefaults.standard.removeObject(forKey:"disableSmart."+id)
            recordAppends = recordAppends.filter { $0.key.workspace != id }
            if paired?.id==id {activateComputer(nil)}
        } catch {self.error="无法移除配对，请稍后重试"}
    }
    func pendingCount(_ pair:PairedMac) -> Int {
        drafts.filter {$0.serverID==pair.info.server_id && $0.fingerprint==pair.info.fingerprint}.count + pendingChatMessages.filter {$0.serverID==pair.info.server_id && $0.fingerprint==pair.info.fingerprint}.count
    }
    func cancelPairing() {
        guard pairingInFlight else {return}
        pairingCancelled=true;waiting=false;candidate=nil;deviceGeneration=UUID()
        rebuildConnectionTransport()
        if let pair=paired {configure(pair)}
    }
    private func transport(_ info: PairInfo, urls: [String], preferred: String? = nil) async throws -> String {
        let relayKey = info.server_id + ":" + (info.company_routes?.sorted().joined(separator:",") ?? "normal")
        if relayServerID != relayKey {
            wifiRelay?.stop();bluetoothRelay?.stop();wifiRelay = info.permits("wifi") ? try? WiFiRelay(serverID:info.server_id) : nil;relayServerID = relayKey
            bluetoothRelay = info.permits("bluetooth") ? try? BluetoothRelay(serverID:info.server_id) : nil
            bluetoothRelay?.diagnostic = {pairingDiagnostic("bluetooth-"+$0)}
            bluetoothRelay?.onAvailable = { [weak self] in Task {await self?.connect()} }
            wifiRelay?.diagnostic = {pairingDiagnostic("wifi-"+$0)}
            wifiRelay?.onAvailable = { [weak self] in Task { await self?.connect() } }
        }
        #if DEBUG
        let bluetoothOnly=ProcessInfo.processInfo.arguments.contains("--bluetooth-only")
        #else
        let bluetoothOnly=false
        #endif
        let preferBluetooth=preferred == "bluetooth"
        if !bluetoothOnly {wifiRelay?.start()};bluetoothRelay?.start()
        let wifi = wifiRelay, bluetooth=bluetoothRelay
        return try await withThrowingTaskGroup(of:String.self) { group in
            #if DEBUG
            let wifiOnly = ProcessInfo.processInfo.arguments.contains("--wifi-only")
            let nearbyOnly = bluetoothOnly || wifiOnly || ProcessInfo.processInfo.arguments.contains("--nearby-only")
            #else
            let nearbyOnly = false, wifiOnly = false
            #endif
            let directURLs=urls.filter { !(URLComponents(string:$0)?.host?.hasPrefix("169.254.") ?? false) }
            if !nearbyOnly && !bluetoothOnly {
                for url in directURLs.prefix(9) { group.addTask {
                    return try await PairingTLSProbe.verifiedWhileDiscovering(url,fingerprint:info.fingerprint)
                }}
            }
            if let wifi, !bluetoothOnly { group.addTask {try await wifi.verifiedEndpoint(fingerprint:info.fingerprint) } }
            if let bluetooth, !wifiOnly {group.addTask {if !bluetoothOnly && !preferBluetooth {try await Task.sleep(for:.seconds(4))};let endpoint = try await bluetooth.endpoint();return try await PairingTLSProbe.verified(endpoint,fingerprint:info.fingerprint)}}
            var failure: Error = PairingTransportFailure.timedOut
            while !group.isEmpty {
                do { if let endpoint = try await group.next() { group.cancelAll();return endpoint } }
                catch { failure = error }
            }
            throw failure
        }
    }
    private func configure(_ pair: PairedMac, pairing: Bool = false, endpoint: String? = nil) {
        if !pairing {
            activateLibraryCache(pair);activateChatCache(pair)
            if captureWorkspace != pair.id {
                captureWorkspace = pair.id
                let url = captureReceiptURL(pair)
                captureReceipts = (try? JSONDecoder().decode([CaptureReceipt].self,from:Data(contentsOf:url))) ?? []
            }
        }
        session?.invalidateAndCancel();sessionEndpoint = endpoint ?? pair.info.url
        session = pinnedSession(pair, pairing:pairing)
    }
    private func pinnedSession(_ pair: PairedMac, pairing: Bool = false) -> URLSession {
        let configuration = URLSessionConfiguration.ephemeral;configuration.timeoutIntervalForRequest = 15;configuration.timeoutIntervalForResource = pairing ? 20 : 900
        configuration.httpMaximumConnectionsPerHost = 2
        configuration.waitsForConnectivity = pairing
        configuration.connectionProxyDictionary = [:]
        return URLSession(configuration:configuration,delegate:PinnedSession(pair.info.fingerprint),delegateQueue:nil)
    }
    func discover() { guard let paired, paired.info.company_routes == nil, !discovering else { return };discovering = true;browser.searchForServices(ofType:"_stellar-sec._tcp.",inDomain:"local.") }
    func netServiceBrowser(_ browser: NetServiceBrowser, didFind service: NetService, moreComing: Bool) { services.append(service);service.delegate = self;service.resolve(withTimeout:5) }
    func netServiceBrowser(_ browser: NetServiceBrowser, didRemove service: NetService, moreComing: Bool) { services.removeAll { $0 == service } }
    func netServiceDidResolveAddress(_ sender: NetService) {
        guard services.contains(sender), let pair = paired else { return }
        let txt = NetService.dictionary(fromTXTRecord:sender.txtRecordData() ?? Data())
        guard let id = txt["id"], String(data:id,encoding:.utf8) == pair.info.server_id else { return }
        let endpoints=discoveredLANEndpoints(addresses:sender.addresses ?? [],hostname:sender.hostName,port:sender.port)
        guard !endpoints.isEmpty else {return}
        // Discovery is a hint, never overwrite a verified USB/Tailscale address.
        let hints=endpoints + pair.info.connectionURLs.map { raw in
            guard var value = URLComponents(string:raw) else { return raw };value.port = sender.port;return value.string ?? raw
        } + discoveredURLs
        discoveredURLs=Array((NSOrderedSet(array:hints).array as? [String] ?? endpoints).prefix(16))
        Task { await connect() }
    }
    private func request(_ path: String, body: [String:Any]? = nil, using pair: PairedMac? = nil, timeout: TimeInterval? = nil, endpoint: String? = nil, uploadKey:String? = nil, sent: AttachmentSendProgress? = nil) async throws -> [String:Any] {
        let protectedWrite = body != nil && (path == "/ingest" || path.hasSuffix("/attachments") || path.hasSuffix("/messages"))
        if protectedWrite {
            guard privacySupported else {
                throw NSError(domain:"Companion",code:426,userInfo:[NSLocalizedDescriptionKey:"请先更新电脑端，再从手机归档或发送消息。"])
            }
        }
        let chatFiles = body?["attachment"] != nil || body?["attachments"] != nil
        let route = protectedWrite ? (chatFiles ? "/privacy-v2" : "/privacy-v1") + path : path
        guard let pair = pair ?? paired, let url = URL(string:(endpoint ?? sessionEndpoint) + route), url.scheme=="https", let session else { throw NSError(domain:"Companion",code:1,userInfo:[NSLocalizedDescriptionKey:"请先扫码配对"]) }
        guard pair.id == (candidate ?? paired)?.id else {throw CancellationError()}
        let alternateSession = endpoint.map { _ in pinnedSession(pair) }
        defer { alternateSession?.invalidateAndCancel() }
        let generation=deviceGeneration
        if body != nil {activeWrites += 1}
        defer {if body != nil {activeWrites -= 1}}
        var request = URLRequest(url:url);if path == "/status" { request.timeoutInterval = 12 };if path == "/pair" { request.timeoutInterval = 15 };request.setValue("Bearer " + pair.credential,forHTTPHeaderField:"Authorization")
        if let body {
            let encoded = try MobileUploadBody.encode(body,binary:protectedWrite && binaryUploads)
            request.httpMethod = "POST"
            request.httpBody = encoded.data
            request.setValue(encoded.type,forHTTPHeaderField:"Content-Type")
            if path == "/ask" { request.timeoutInterval = 300 }
        }
        if let timeout { request.timeoutInterval = timeout }
        var progressTask: Task<Void,Never>?
        if let uploadKey, uploadProgressAvailable {
            let attempt=UUID().uuidString.replacingOccurrences(of:"-",with:"").lowercased()
            request.setValue(attempt,forHTTPHeaderField:"X-Stellar-Upload")
            let address=endpoint ?? sessionEndpoint
            progressTask=Task { await pollUpload(address:address,pair:pair,attempt:attempt,key:uploadKey) }
        }
        defer {
            progressTask?.cancel()
            if let uploadKey { uploadProgress[uploadKey]=nil }
        }
        let data:Data,response:URLResponse
        do {
            let connection = alternateSession ?? session
            if let sent, let payload = request.httpBody {
                request.httpBody = nil
                (data,response) = try await connection.upload(for:request,from:payload,delegate:sent)
            } else {
                (data,response) = try await connection.data(for:request)
            }
        }
        catch {if generation != deviceGeneration {throw CancellationError()};throw error}
        guard generation==deviceGeneration, pair.id == (candidate ?? paired)?.id else {throw CancellationError()}
        let result = try JSONSerialization.jsonObject(with:data) as? [String:Any] ?? [:]
        let status = (response as? HTTPURLResponse)?.statusCode ?? 500
        guard (200...299).contains(status) else {
            let domain = result["model_consent_required"] as? Bool == true ? "MobileModelPrivacy" : "Companion"
            throw NSError(domain:domain,code:status,userInfo:[NSLocalizedDescriptionKey:result["error"] as? String ?? "连接未完成，请重试"])
        }
        return result
    }
    private func pollUpload(address:String,pair:PairedMac,attempt:String,key:String) async {
        guard let url=URL(string:address+"/upload-progress/"+attempt),url.scheme=="https" else { return }
        let session=pinnedSession(pair)
        defer { session.invalidateAndCancel() }
        var request=URLRequest(url:url,timeoutInterval:4)
        request.setValue("Bearer "+pair.credential,forHTTPHeaderField:"Authorization")
        while !Task.isCancelled {
            if let (data,response)=try? await session.data(for:request),
               (response as? HTTPURLResponse)?.statusCode==200,
               let value=try? JSONDecoder().decode(UploadProgress.self,from:data),
               !Task.isCancelled, value.total>0, (0...value.total).contains(value.received) {
                uploadProgress[key]=value
            }
            try? await Task.sleep(for:.seconds(1.5))
        }
    }
    func modelPrivacy() async throws -> ModelPrivacy {
        ModelPrivacy(try await request("/model-privacy", timeout: 12))
    }
    func setModelPrivacy(_ approved: Bool, fingerprint: String, workspace: String, summary: Bool = false) async throws -> ModelPrivacy {
        guard workspace == workspaceID else { throw CancellationError() }
        return ModelPrivacy(try await request("/model-privacy", body: ["approved": approved, "fingerprint": fingerprint, "scope": summary ? "summary" : "chat"], timeout: 12))
    }
    func pair(_ raw: String, requestAccepted: (() -> Void)? = nil) async {
        guard credentialStoreAvailable else {error="无法读取已保存的电脑，请解锁手机后重新打开 App";return}
        guard canChangeComputer else {error="正在提交内容，请完成后再添加电脑";return}
        if paired != nil || !computers.computers.isEmpty {selectedTab="device"}
        pairingInFlight=true;pairingCancelled=false
        defer {pairingInFlight=false}
        pairingDiagnostic("begin")
        do {
            let info=try PairInfo.pairingCode(raw)
            let identity=PairedMac.identity(serverID:info.server_id,fingerprint:info.fingerprint)
            guard computers.computers.count<10 || computers.computers.contains(where:{$0.id==identity}) else {
                throw NSError(domain:"Pairing",code:3,userInfo:[NSLocalizedDescriptionKey:"最多保存 10 台电脑，请先移除不再使用的电脑"])
            }
            deviceGeneration=UUID();rebuildConnectionTransport();error=""
            if var existing=computers.computers.first(where:{$0.id==identity}) {
                existing.info=info;existing.info.secret=nil;candidate=existing
                let endpoint=try await transport(info,urls:info.connectionURLs,preferred:existing.transport)
                guard !pairingCancelled,!Task.isCancelled else {throw CancellationError()}
                if !endpoint.hasPrefix("https://127.0.0.1:") {existing.info.url=endpoint}
                configure(existing,pairing:true,endpoint:endpoint)
                do {
                    let response=try await request("/status",using:existing)
                    guard response["server_id"] as? String==info.server_id else {throw URLError(.serverCertificateUntrusted)}
                    try remember(existing);activateComputer(computers.selected)
                    requestAccepted?();pairingInFlight=false;await connect();return
                } catch {
                    // A revoked credential needs fresh approval; the other saved
                    // computers and their credentials remain untouched.
                    guard (error as NSError).domain=="Companion",(error as NSError).code==401 else {throw error}
                }
            }
            let credential=Data((0..<48).map {_ in UInt8.random(in:0...255)}).base64EncodedString()
            let pair=PairedMac(info:info,credential:credential)
            candidate=pair
            let endpoint=try await transport(info,urls:info.connectionURLs)
            guard !pairingCancelled,!Task.isCancelled else {throw CancellationError()}
            configure(pair,pairing:true,endpoint:endpoint)
            let result=try await request("/pair",body:["secret":info.secret!,"credential":credential,"name":UIDevice.current.name],using:pair)
            guard result["server_id"] as? String==info.server_id else {throw URLError(.serverCertificateUntrusted)}
            code=result["code"] as? String ?? "";waiting=true;status="请在 Mac 上核对数字并允许配对"
            requestAccepted?()
            let deadline=Date().addingTimeInterval(300)
            while waiting && Date()<deadline {
                try await Task.sleep(for:.seconds(2))
                let response=try await request("/pair/status",using:pair)
                if response["approved"] as? Bool==true {
                    try remember(pair);activateComputer(computers.selected)
                    pairingInFlight=false;await connect();return
                }
            }
            if !waiting {throw CancellationError()}
            throw NSError(domain:"Pairing",code:2,userInfo:[NSLocalizedDescriptionKey:"配对已超时，请刷新二维码后重新扫码"])
        } catch {
            pairingDiagnostic("failed",error:error)
            waiting=false;code="";candidate=nil
            // Restore the previous active computer after a cancelled, rejected
            // or unreachable addition. Approval alone changes the saved list.
            deviceGeneration=UUID();rebuildConnectionTransport()
            if let pair=paired {configure(pair);discover();status="正在连接 \(pair.displayName)…"}
            else {status="配对未完成"}
            self.error=PairingConnectionFailure.message(error)
        }
    }
    private func canRefreshSession(after error:Error) -> Bool {
        let value=error as NSError
        return value.domain==NSURLErrorDomain && [-1001,-1004,-1005,-1009,-1200].contains(value.code)
    }
    func enteredBackground() {inBackground=true;resumePolicy.enteredBackground()}
    private func rebuildConnectionTransport() {
        smartDesktop=nil;syncedRelay=nil;routeScores.removeAll();routeEpoch=UUID()
        // Invalidate the previous attempt before cancelling it. A completion
        // delivered after foregrounding must not overwrite the new connection.
        connectionGeneration = UUID();connectionTask?.cancel();connectionTask = nil;connecting = false
        cancelLibraryRefresh()
        session?.invalidateAndCancel();session = nil;sessionEndpoint = "";nextDirectProbe = .distantPast;online = false
        wifiRelay?.onAvailable = nil;bluetoothRelay?.onAvailable = nil
        wifiRelay?.stop();bluetoothRelay?.stop();wifiRelay = nil;bluetoothRelay = nil;relayServerID = ""
        browser.stop();discovering = false
        for service in services {service.delegate = nil;service.stop()}
        services.removeAll();discoveredURLs.removeAll();discover()
        pairingDiagnostic("resume-transport-rebuilt")
    }
    func resumeConnection() async {
        inBackground=false
        guard let pair=paired,!waiting,!pairingInFlight else {return}
        // Let a live upload/question finish. The polling connection will apply
        // the pending foreground rebuild after that operation releases its state.
        guard !busy,!flushing,!chatSubmitting,activeWrites==0 else {return}
        let freshTransport = resumePolicy.needsFreshTransport()
        let start=Date()
        if freshTransport {
            rebuildConnectionTransport()
        } else {
            guard !connecting else {return}
            bluetoothRelay?.reconnectKnownPeer()
            if online,session != nil {
                await connect(quickResume:true)
                if online {
                    pairingDiagnostic("resume-reused-ms-\(Int(Date().timeIntervalSince(start)*1000))")
                    return
                }
                guard mayRetryConnection else {return}
                // A failed carrier must be rebuilt too, not just its TLS session.
                rebuildConnectionTransport()
            }
        }
        guard !Task.isCancelled else {return}
        status="正在连接 \(pair.displayName)…"
        await connect()
        pairingDiagnostic("resume-\(online ? "connected":"pending")-ms-\(Int(Date().timeIntervalSince(start)*1000))")
    }
    func connect(quickResume:Bool=false) async {
        guard !inBackground,!waiting,!pairingInFlight,paired != nil else {return}
        if !busy,!flushing,!chatSubmitting,activeWrites==0,resumePolicy.needsFreshTransport() {rebuildConnectionTransport()}
        guard connectionTask == nil else {return}
        let generation=UUID();connectionGeneration=generation
        let task=Task {await self.performConnect(quickResume:quickResume,generation:generation)}
        connectionTask=task
        await task.value
        if connectionGeneration==generation {connectionTask=nil}
    }
    private func performConnect(quickResume:Bool,generation:UUID) async {
        guard connectionGeneration==generation,!Task.isCancelled,!waiting,!pairingInFlight,!connecting,var pair=paired else {return}
        connecting = true;mayRetryConnection=false;defer {if connectionGeneration==generation {connecting=false}}
        do {
            let urls = pair.info.probeURLs(discovered:discoveredURLs)
            let refresh = routeRefreshPending && !busy && !flushing && !chatSubmitting && activeWrites == 0
            if refresh { routeRefreshPending=false }
            var endpoint = online && session != nil && !refresh ? sessionEndpoint : try await transport(pair.info,urls:urls,preferred:pair.transport)
            guard connectionGeneration==generation,!Task.isCancelled else {return}
            let usingRelay = online && (pair.transport == "bluetooth" || pair.transport == "wifi")
            var allowDirectProbe = !refresh && usingRelay && Date() >= nextDirectProbe && !busy && !flushing && !chatSubmitting && activeWrites==0
            #if DEBUG
            if ["--nearby-only","--bluetooth-only","--wifi-only"].contains(where:ProcessInfo.processInfo.arguments.contains) {
                allowDirectProbe=false
            }
            #endif
            if allowDirectProbe {
                nextDirectProbe=Date().addingTimeInterval(30)
                let direct=urls.filter { url in
                    let host=URLComponents(string:url)?.host ?? ""
                    return host != "127.0.0.1" && !host.hasPrefix("169.254.")
                }
                if let verified=await PairingTLSProbe.firstVerifiedDirect(direct,fingerprint:pair.info.fingerprint,timeout:2) {
                    endpoint=verified
                }
            }
            guard connectionGeneration==generation,!Task.isCancelled else {return}
            if session == nil {configure(pair,endpoint:endpoint)}
            let value:[String:Any]
            // Even a stable Tailscale IP can have a stale pooled socket after roaming.
            var refreshed=refresh
            do {
                value=try await request("/status",using:pair,timeout:quickResume ? 3:nil,endpoint:!refresh && endpoint==sessionEndpoint ? nil:endpoint)
            } catch {
                guard connectionGeneration==generation,!Task.isCancelled,canRefreshSession(after:error) else {throw error}
                if online {
                    // The current carrier failed. Offer offline capture while alternatives are probed.
                    online=false
                    status="\(pair.displayName) 离线 · 内容保留在手机"
                    endpoint=try await transport(pair.info,urls:urls)
                } else if !quickResume {throw error}
                guard connectionGeneration==generation,!Task.isCancelled else {return}
                value=try await request("/status",using:pair,timeout:6,endpoint:endpoint)
                refreshed=true
            }
            guard connectionGeneration==generation,!Task.isCancelled,!pairingInFlight,paired?.info.server_id==pair.info.server_id else {return}
            guard value["server_id"] as? String == pair.info.server_id else { throw URLError(.serverCertificateUntrusted) }
            if session == nil || sessionEndpoint != endpoint || refreshed {
                session?.finishTasksAndInvalidate()
                session=pinnedSession(pair);sessionEndpoint=endpoint
            }
            let grants = value["company_routes"] as? [String]
            let remote = grants == nil ? PairInfo.downloadRelay(value["download_relay"] as? String ?? "") : nil
            if grants != pair.info.company_routes || remote != syncedRelay || smartDesktop != pair.id {
                routeScores.removeAll();routeEpoch=UUID()
            }
            if grants != pair.info.company_routes { relayServerID = "" }
            syncedRelay=remote
            smartDesktop=grants==nil && value["smart_downloads"] as? Bool==true ? pair.id:nil
            pair.info.company_routes = grants
            if pair.info.company_routes != nil {
                browser.stop();discovering=false;discoveredURLs.removeAll()
                for service in services {service.delegate=nil;service.stop()}
                services.removeAll()
                if !pair.info.permits("wifi") {wifiRelay?.stop();wifiRelay=nil}
                if !pair.info.permits("bluetooth") {bluetoothRelay?.stop();bluetoothRelay=nil}
            }
            let nearby=endpoint.hasPrefix("https://127.0.0.1:")
            if !nearby {pair.info.url=endpoint}
            if let urls = value["urls"] as? [String], urls.count <= 8 {
                let port = URLComponents(string:pair.info.url)?.port ?? 443
                pair.info.urls = urls.filter { raw in
                    guard let value = URLComponents(string:raw) else { return false }
                    return value.scheme == "https" && value.host != nil && value.user == nil && value.password == nil && value.query == nil && value.fragment == nil && value.path.isEmpty && (value.port ?? 443) == port
                }
            }
            let wireless = await wifiRelay?.ownsEndpoint(endpoint) ?? false
            let bluetooth = await bluetoothRelay?.ownsEndpoint(endpoint) ?? false
            guard connectionGeneration==generation,!Task.isCancelled else {return}
            pair.transport = bluetooth ? "bluetooth" : wireless ? "wifi" : "direct"
            if bluetooth {
                bluetoothRelay?.rememberVerifiedPeer()
                if !chatSubmitting && !flushing { suspendIdleUploadWiFi() }
            }
            pairingDiagnostic(bluetooth ? "connected-bluetooth-verified" : wireless ? "connected-wifi-verified" : nearby ? "connected-nearby-verified" : "connected-direct-verified")
            try remember(pair);paired = computers.selected
            privacySupported = value["privacy_version"] as? Int == 1
            captureStatusAvailable = value["capture_receipts"] as? Bool == true
            reuseActiveChat = value["reuse_active_chat"] as? Bool == true
            chatAttachmentsAvailable = value["chat_attachments"] as? Bool == true
            multiAttachmentsAvailable = value["multi_attachments"] as? Bool == true
            binaryUploads = value["binary_attachments_v1"] as? Bool == true
            uploadProgressAvailable = value["upload_progress"] as? Bool == true
            online = true;status = "已连接 · \(pair.displayName)";error = "";discover();await flush();await flushChatMessages()
        } catch {
            guard connectionGeneration==generation,!Task.isCancelled else {return}
            mayRetryConnection=canRefreshSession(after:error)
            pairingDiagnostic("connect-failed",error:error)
            wifiRelay?.rediscover()
            session?.finishTasksAndInvalidate();session = nil
            online = false;status = "\(pair.displayName) 离线 · 内容保留在手机"
            if (error as NSError).code == 401 { self.error = "此手机已被移除，请重新配对" }
        }
    }
    private func persist(_ next: [Draft]) throws {
        let data = try JSONEncoder().encode(next);try data.write(to:queueURL,options:[.atomic,.completeFileProtectionUntilFirstUserAuthentication]);var values = URLResourceValues();values.isExcludedFromBackup = true;var url = queueURL;try? url.setResourceValues(values);drafts = next
    }
    func enqueue(text: String, files: [ChatAttachment], workspace:String, id: String = UUID().uuidString, noteReference: String? = nil) async -> Bool {
        guard workspace==workspaceID else {return false}
        guard let pair = paired else { error = "请先配对电脑";return false }
        guard !text.trimmingCharacters(in:.whitespacesAndNewlines).isEmpty || !files.isEmpty else { return false }
        if let queued = drafts.first(where: { $0.id == id }) { return queued.serverID == pair.info.server_id && queued.fingerprint == pair.info.fingerprint }
        guard ChatAttachment.fits(files), drafts.count < 50 else { error = "附件最多 8 个，合计最多 10 MB。";return false }
        if files.count>1, online, !multiAttachmentsAvailable { error = "请更新电脑端以发送多个附件。";return false }
        do {
            let single = files.count == 1 ? files.first : nil
            try persist(drafts + [Draft(id:id,serverID:pair.info.server_id,fingerprint:pair.info.fingerprint,text:text,filename:single?.name,data:single?.data.base64EncodedString(),created:noteReference ?? ISO8601DateFormatter().string(from:Date()),attachmentBatch:files.count>1 ? files : nil)])
            error = ""
            Task { await flush() }
            return true
        }
        catch { self.error = "手机空间不足，内容尚未保存，请保留原内容";return false }
    }
    func removeDraft(_ id: String) {
        guard id != sendingDraftID,currentDrafts.contains(where:{$0.id==id}) else {return}
        do { try persist(drafts.filter { $0.id != id });captureRetryAfter[id]=nil }
        catch { self.error = "无法移除待发送内容" }
    }
    func retryDraft(_ id:String) async {
        guard online,!flushing,currentDrafts.contains(where:{$0.id==id}),
              let index=drafts.firstIndex(where:{$0.id==id}) else { return }
        var next=drafts
        next[index].lastError=nil
        do { try persist(next) } catch { self.error="无法保存待发消息";return }
        captureRetryAfter[id]=nil
        await flush(only:id)
    }
    func flush(only id:String?=nil) async {
        guard online, !flushing, let pair = paired else { return }
        guard !currentDrafts.isEmpty else { return }
        flushing = true
        defer {
            flushing = false;sendingDraftID=nil
            if paired?.transport == "bluetooth", !chatSubmitting { suspendIdleUploadWiFi() }
        }
        while let draft = currentDrafts.first(where: {
            (id==nil || id==$0.id)
                && (multiAttachmentsAvailable || $0.attachmentBatch == nil)
                && $0.lastError==nil && (captureRetryAfter[$0.id] ?? .distantPast)<=Date()
        }) {
            sendingDraftID=draft.id
            captureUploadTransport=nil
            defer { captureUploadTransport=nil }
            var content: [String:Any] = ["text":draft.text,"note_reference":draft.created]
            if let files = draft.attachmentBatch { content["attachments"] = files.map(\.payload) }
            else if let file = draft.filename, let data = draft.data {
                content["filename"] = file
                if binaryUploads, let bytes = Data(base64Encoded:data) { content["data"] = bytes }
                else { content["data"] = data }
            }
            else if let url = URL(string:draft.text.trimmingCharacters(in:.whitespacesAndNewlines)), ["https","http"].contains(url.scheme ?? ""), !draft.text.contains("\n") { content["url"] = url.absoluteString;content["text"] = "" }
            do {
                let size = draft.attachmentBatch.map { $0.reduce(0) { $0 + $1.data.count } } ?? draft.data.map { $0.utf8.count * 3 / 4 }
                let upload = try await attachmentUpload(using:pair,size:size)
                captureUploadTransport=upload.transport
                let response = try await request("/ingest",body:["request_id":draft.id,"content":content],using:pair,timeout:upload.timeout,endpoint:upload.endpoint,uploadKey:size==nil ? nil : draft.id)
                if let value = (response["capture"] ?? response["item"]) as? [String:Any] {
                    let receipt = CaptureReceipt(value)
                    if !receipt.id.isEmpty {
                        captureRevision += 1
                        saveCaptureReceipts([receipt] + captureReceipts.filter {$0.id != receipt.id}, pair:pair)
                    }
                }
                try persist(drafts.filter { $0.id != draft.id })
                captureRetryAfter[draft.id]=nil
                libraryCache?.invalidate()
                if let cache=libraryCache {try? cache.save(to:libraryCacheURL)}
            }
            catch {
                if Task.isCancelled { return }
                captureRetryAfter[draft.id]=Date().addingTimeInterval(10)
                let failure=error as NSError
                if failure.domain=="Companion", (400..<500).contains(failure.code),
                   let index=drafts.firstIndex(where:{$0.id==draft.id}) {
                    var next=drafts;next[index].lastError=error.localizedDescription
                    try? persist(next)
                }
                if id != nil || failure.domain==NSURLErrorDomain { return }
            }
            if id != nil { break }
        }
        if !multiAttachmentsAvailable,currentDrafts.contains(where:{$0.attachmentBatch != nil}) { error = "请更新电脑端以发送多个附件。" }
        else if error == "请更新电脑端以发送多个附件。" { error = "" }
    }
    private func captureReceiptURL(_ pair: PairedMac) -> URL {
        cacheURL("capture-receipts",serverID:pair.info.server_id,fingerprint:pair.info.fingerprint)
    }
    private func saveCaptureReceipts(_ receipts: [CaptureReceipt], pair: PairedMac) {
        let next = Array(receipts.prefix(8))
        guard captureReceipts != next else {return}
        captureReceipts = next
        if let data = try? JSONEncoder().encode(next) {try? ChatCache.protectedWrite(data,to:captureReceiptURL(pair))}
    }
    func refreshCaptureReceipts() async {
        guard online,captureStatusAvailable,let pair=paired else {return}
        let revision=captureRevision
        do {
            let value=try await request("/captures",using:pair,timeout:8)
            guard !Task.isCancelled, revision==captureRevision, captureWorkspace==pair.id,
                  let rows=value["captures"] as? [[String:Any]] else {return}
            saveCaptureReceipts(rows.map(CaptureReceipt.init).filter {!$0.id.isEmpty},pair:pair)
        } catch {
            // Keep the last verified statuses during temporary connection failures.
        }
    }
    private func activateLibraryCache(_ pair: PairedMac) {
        guard libraryCache?.belongsTo(serverID:pair.info.server_id,fingerprint:pair.info.fingerprint) != true else {return}
        cancelLibraryRefresh();libraryQuery="";records=[];libraryUpdatedAt=nil;libraryMessage=""
        libraryCache=LibraryCache.load(from:cacheURL("library",serverID:pair.info.server_id,fingerprint:pair.info.fingerprint),serverID:pair.info.server_id,fingerprint:pair.info.fingerprint)
        showLibrarySnapshot(query:"")
    }
    private func showLibrarySnapshot(query:String) {
        let snapshot=libraryCache?.snapshots[query]
        records=snapshot?.records ?? [];libraryUpdatedAt=snapshot?.updatedAt
    }
    private func cancelLibraryRefresh() {
        libraryGeneration=UUID();libraryTask?.cancel();libraryTask=nil;libraryRequestQuery=nil;libraryRefreshing=false
    }
    func openLibrary() async {await search(libraryQuery,force:false)}
    func search(_ text: String,force:Bool=true) async {
        guard let pair=paired else {return}
        activateLibraryCache(pair)
        let query=String(text.prefix(200))
        libraryQuery=query;showLibrarySnapshot(query:query)
        guard online else {
            libraryMessage=libraryUpdatedAt == nil ? "连接 Mac 后加载资料":"离线缓存 · 连接后自动更新"
            return
        }
        if let task=libraryTask,libraryRequestQuery==query {await task.value;return}
        if libraryTask != nil {cancelLibraryRefresh()}
        if !force,libraryCache?.snapshots[query]?.isFresh() == true {libraryMessage="";return}
        cancelLibraryRefresh()
        let generation=UUID();libraryGeneration=generation;libraryRequestQuery=query;libraryRefreshing=true;libraryMessage=""
        let task=Task {await self.fetchLibrary(query:query,pair:pair,generation:generation)}
        libraryTask=task
        await task.value
        if libraryGeneration==generation {libraryTask=nil;libraryRequestQuery=nil;libraryRefreshing=false}
    }
    private func fetchLibrary(query:String,pair:PairedMac,generation:UUID) async {
        do {
            let escaped=query.addingPercentEncoding(withAllowedCharacters:.urlQueryAllowed.subtracting(CharacterSet(charactersIn:"&+#?"))) ?? ""
            let value=try await request("/items?q="+escaped,using:pair,timeout:30)
            guard !Task.isCancelled,libraryGeneration==generation,paired?.info.server_id==pair.info.server_id,
                  libraryCache?.belongsTo(serverID:pair.info.server_id,fingerprint:pair.info.fingerprint)==true else {return}
            guard let items=value["items"] as? [[String:Any]] else {throw URLError(.cannotParseResponse)}
            libraryCache?.update(items.map(Record.init),query:query)
            if let cache=libraryCache {try? cache.save(to:libraryCacheURL)}
            if libraryQuery==query {showLibrarySnapshot(query:query);libraryMessage=""}
        } catch {
            guard !Task.isCancelled,libraryGeneration==generation else {return}
            libraryMessage=libraryUpdatedAt == nil ? "暂时无法加载资料，请稍后下拉重试":"更新未完成，继续显示上次的资料"
        }
    }
    func ask(_ text: String) async {
        guard online else {error="请先连接电脑";return}
        guard !text.trimmingCharacters(in:.whitespacesAndNewlines).isEmpty else {return}
        let generation=deviceGeneration
        // Search can invoke chat before its tab has refreshed the cached
        // selection. Resolve a conversation removed on the computer first.
        await syncChatList()
        guard generation==deviceGeneration else {return}
        if await enqueueChat(text),generation==deviceGeneration { selectedTab="chat" }
    }
    var currentChatQueue:[PendingChatMessage] {
        guard let pair=paired else {return []}
        return pendingChatMessages.filter {$0.serverID==pair.info.server_id && $0.fingerprint==pair.info.fingerprint}
    }
    private func activateChatCache(_ pair:PairedMac) {
        guard chatCache?.serverID != pair.info.server_id || chatCache?.fingerprint != pair.info.fingerprint else {return}
        chatCache=ChatCache.load(cacheURL("chat",serverID:pair.info.server_id,fingerprint:pair.info.fingerprint),serverID:pair.info.server_id,fingerprint:pair.info.fingerprint)
        chatThreads=chatCache?.threads ?? [];selectedChatID=chatCache?.selectedID ?? "";chatSnapshot=chatCache?.snapshots[selectedChatID]
        chatInput=chatInputs[pair.id+":"+selectedChatID] ?? ""
        chatFiles=chatDraftFiles[pair.id+":"+selectedChatID] ?? []
        chatPartial="";partialMessageID="";partialOffset=0;chatStage="";chatNotice=""
    }
    private func saveChatCache() {if var cache=chatCache {cache.selectedID=selectedChatID;try? cache.save(chatCacheURL);chatCache=cache}}
    private func chatPath(_ id:String) -> String {"/chats/"+(id.addingPercentEncoding(withAllowedCharacters:.alphanumerics) ?? "")}
    func selectChat(_ id:String) {
        if let pair=paired {
            let oldKey=pair.id+":"+selectedChatID
            let key=pair.id+":"+id
            let previous=chatInput
            let previousFiles=chatFiles
            chatInputs[oldKey]=previous
            chatDraftFiles[oldKey]=previousFiles
            chatInput=chatInputs[key] ?? ""
            chatFiles=chatDraftFiles[key] ?? []
            if selectedChatID.isEmpty, !id.isEmpty, chatInput.isEmpty {
                chatInput=previous
                chatInputs.removeValue(forKey:oldKey)
            }
            if selectedChatID.isEmpty, !id.isEmpty, chatFiles.isEmpty {
                chatFiles=previousFiles
                chatDraftFiles.removeValue(forKey:oldKey)
            }
        }
        selectedChatID=id;chatSnapshot=chatCache?.snapshots[id];chatPartial="";partialMessageID="";partialOffset=0;chatStage="";chatNotice="";saveChatCache()
    }
    private func chatTransportFailed(_ error: Error, on attempted: URLSession?) -> Bool {
        guard canRefreshSession(after:error) else {return false}
        // A late response from a retired carrier cannot invalidate the replacement.
        guard let attempted, attempted === session else {return true}
        pairingDiagnostic("chat-read-transport-failed",error:error)
        attempted.finishTasksAndInvalidate()
        session=nil;online=false
        if let pair=paired {status="正在连接 \(pair.displayName)…"}
        chatNotice="对话同步暂未完成，保留手机缓存"
        Task {await self.connect()}
        return true
    }
    func syncChatList() async {
        guard online,!chatListSyncing,let pair=paired else {return}
        let attempted=session
        let generation=deviceGeneration;chatListSyncing=true;defer {if generation==deviceGeneration {chatListSyncing=false}}
        do {
            let value=try await request("/chats?revision="+(chatCache?.listRevision ?? ""),using:pair)
            guard !Task.isCancelled,paired?.info.server_id==pair.info.server_id,chatCache?.fingerprint==pair.info.fingerprint else {return}
            if value["unchanged"] as? Bool != true {
                guard let chats=value["conversations"] as? [[String:Any]] else {throw URLError(.cannotParseResponse)}
                chatThreads=chats.map(ChatThread.init);chatCache?.threads=chatThreads
                let alive=Set(chatThreads.map(\.id))
                if var cache=chatCache {cache.snapshots=cache.snapshots.filter {alive.contains($0.key)};chatCache=cache}
                if !alive.contains(selectedChatID) {
                    let active=value["active_id"] as? String ?? ""
                    selectChat(alive.contains(active) ? active:chatThreads.first?.id ?? "")
                }
            }
            chatCache?.listRevision=value["revision"] as? String ?? "";saveChatCache();chatNotice=""
        } catch {if !Task.isCancelled, generation==deviceGeneration, !chatTransportFailed(error,on:attempted) {chatNotice="对话同步暂未完成，保留手机缓存"}}
    }
    func syncSelectedChat(older:Bool=false) async {
        let id=selectedChatID
        guard online,!id.isEmpty,chatFetchingID != id,let pair=paired else {return}
        let generation=deviceGeneration
        let attempted=session
        chatFetchingID=id;defer {if generation==deviceGeneration && chatFetchingID==id {chatFetchingID=nil}}
        let before=older ? chatSnapshot?.messages.first?.id ?? "":""
        let revision=older ? "":chatSnapshot?.revision ?? ""
        do {
            let value=try await request(chatPath(id)+"?revision="+revision+"&before="+(before.addingPercentEncoding(withAllowedCharacters:.alphanumerics) ?? "")+"&partial_offset="+String(partialOffset)+"&partial_id="+(partialMessageID.addingPercentEncoding(withAllowedCharacters:.alphanumerics) ?? ""),using:pair)
            guard !Task.isCancelled,selectedChatID==id,paired?.info.server_id==pair.info.server_id,chatCache?.fingerprint==pair.info.fingerprint else {return}
            if value["unchanged"] as? Bool != true {
                guard let messages=value["messages"] as? [[String:Any]] else {throw URLError(.cannotParseResponse)}
                let incoming=messages.map(ChatMessage.init),deleted=Set(value["deleted_ids"] as? [String] ?? [])
                let old=chatSnapshot?.messages.filter {!deleted.contains($0.id)} ?? []
                let ids=Set(incoming.map(\.id))
                let combined=older ? incoming+old.filter {!ids.contains($0.id)}:old.filter {!ids.contains($0.id)}+incoming
                chatSnapshot=ChatSnapshot(id:id,title:value["title"] as? String ?? "对话",revision:older ? "":value["revision"] as? String ?? "",messages:combined,hasMore:older || old.count<=incoming.count ? value["has_more"] as? Bool ?? false:chatSnapshot?.hasMore ?? false)
                chatCache?.snapshots[id]=chatSnapshot;saveChatCache()
            }
            if let progress=value["progress"] as? [String:Any] {
                let mid=progress["message_id"] as? String ?? ""
                if mid != partialMessageID || progress["reset"] as? Bool == true {chatPartial=""}
                partialMessageID=mid;partialOffset=progress["offset"] as? Int ?? 0
                chatPartial += progress["partial"] as? String ?? "";chatStage=progress["stage"] as? String ?? ""
            } else {chatPartial="";partialMessageID="";partialOffset=0;chatStage=""}
            chatNotice=""
        } catch {
            if !Task.isCancelled,generation==deviceGeneration,selectedChatID==id,!chatTransportFailed(error,on:attempted) {
                chatNotice=error.localizedDescription
                if (error as NSError).code==400 && chatNotice.contains("会话不存在") {chatCache?.snapshots.removeValue(forKey:id);chatSnapshot=nil;await syncChatList()}
            }
        }
    }
    func createChat() async {
        guard online,let pair=paired else {chatNotice="连接电脑后可以新建对话";return}
        let generation=deviceGeneration
        do {
            let value=try await request("/chats",body:["request_id":UUID().uuidString],using:pair)
            guard let id=value["chat_id"] as? String else {throw URLError(.cannotParseResponse)}
            await syncChatList()
            guard generation==deviceGeneration else {return}
            selectChat(id);await syncSelectedChat()
        } catch {if generation==deviceGeneration {chatNotice=error.localizedDescription}}
    }
    private func persistChatQueue(_ messages:[PendingChatMessage]) throws {
        try ChatCache.protectedWrite(JSONEncoder().encode(messages),to:chatQueueURL);pendingChatMessages=messages
    }
    func enqueueChat(_ text:String, workspace:String?=nil, chatID:String?=nil, files:[ChatAttachment]=[]) async -> Bool {
        guard workspace==nil || workspace==workspaceID, chatID==nil || chatID==selectedChatID else {return false}
        guard let pair=paired else {chatNotice="请先连接电脑";return false}
        guard (!text.trimmingCharacters(in:.whitespacesAndNewlines).isEmpty || !files.isEmpty),text.count<=4000,pendingChatMessages.count<50 else {chatNotice="消息最多 4000 字，待发送消息最多 50 条";return false}
        if !files.isEmpty {
            guard chatAttachmentsAvailable || !online else {chatNotice="请更新电脑端后再发送聊天附件。";return false}
            guard files.count<=1 || multiAttachmentsAvailable || !online else {chatNotice="请更新电脑端以发送多个附件。";return false}
            guard ChatAttachment.fits(files) else {chatNotice="附件最多 8 个，合计最多 10 MB。";return false}
        }
        let generation=deviceGeneration
        let selected=selectedChatID
        if online {
            guard privacySupported else { chatNotice = "请更新电脑端后再发送消息。"; return false }
            do {
                let permission = try await modelPrivacy()
                guard generation==deviceGeneration, selected.isEmpty || selected==selectedChatID else {return false}
                guard permission.approved else { showPrivacy = true; return false }
            } catch { chatNotice = error.localizedDescription; return false }
        }
        var destination=selectedChatID
        if destination.isEmpty {
            guard online else {chatNotice="连接电脑后才能发送首条消息，输入已保留。";return false}
            do {
                // Refresh first for older desktops. The current server also
                // resolves reuse-or-create atomically with desktop chat writes.
                if !reuseActiveChat {await syncChatList()}
                guard generation==deviceGeneration else {return false}
                destination=selectedChatID
                if destination.isEmpty {
                    guard reuseActiveChat else {chatNotice="请更新电脑端后从输入框发起新对话。";return false}
                    let value=try await request("/chats",body:["request_id":UUID().uuidString,"reuse_active":true],using:pair)
                    guard let id=value["chat_id"] as? String,!id.isEmpty else {throw URLError(.cannotParseResponse)}
                    destination=id
                }
            } catch {chatNotice=error.localizedDescription;return false}
        }
        guard generation==deviceGeneration,pendingChatMessages.count<50 else {return false}
        let queuedBytes = pendingChatMessages.flatMap(\.files).reduce(0) { $0 + $1.data.count }
        guard queuedBytes + files.reduce(0, { $0 + $1.data.count }) <= 30*1024*1024 else {
            chatNotice="待发送聊天附件合计最多 30 MB。";return false
        }
        do {
            try persistChatQueue(pendingChatMessages+[PendingChatMessage(serverID:pair.info.server_id,fingerprint:pair.info.fingerprint,chatID:destination,text:text,attachment:files.count==1 ? files.first : nil,attachmentBatch:files.count>1 ? files : nil)])
            if selectedChatID.isEmpty {selectChat(destination)}
            chatNotice=""
            Task { await flushChatMessages() }
            return true
        }
        catch {chatNotice="手机暂存失败，请保留输入内容";return false}
    }
    func retryChatMessage(_ id:String) async {
        guard online,!chatSubmitting,currentChatQueue.contains(where:{$0.id==id}) else {return}
        chatRetryAfter[id] = nil
        var messages=pendingChatMessages
        if let index=messages.firstIndex(where:{$0.id==id}) {messages[index].lastError="";do {try persistChatQueue(messages)} catch {chatNotice="无法保存待发消息";return}}
        await flushChatMessages(only:id)
    }
    func removeQueuedChatMessage(_ id:String) {
        guard !chatSubmitting,currentChatQueue.contains(where:{$0.id==id}) else {return}
        do {try persistChatQueue(pendingChatMessages.filter {$0.id != id});chatRetryAfter[id] = nil} catch {chatNotice="无法移除待发消息"}
    }

    func prepareAttachmentTransfer() {
        guard paired?.transport == "bluetooth", online else {return}
        #if DEBUG
        if ProcessInfo.processInfo.arguments.contains("--bluetooth-only") {return}
        #endif
        // Look for the faster carrier while the user takes or selects photos.
        keepUploadWiFiUntil=Date().addingTimeInterval(30)
        wifiRelay?.start()
    }
    private func suspendIdleUploadWiFi() {
        if Date() >= keepUploadWiFiUntil && activeWrites == 0 {wifiRelay?.suspendDiscovery()}
    }

    // Keep the working Bluetooth session for status and small messages. When
    // transferring files, probe faster paths without switching the paired computer.
    private func fasterAttachmentEndpoint(_ pair: PairedMac,timeout:TimeInterval) async -> String? {
        #if DEBUG
        if ProcessInfo.processInfo.arguments.contains("--bluetooth-only") { return nil }
        #endif
        let direct = pair.info.probeURLs(discovered:discoveredURLs)
        let wifi = wifiRelay
        return try? await withThrowingTaskGroup(of:String?.self) { group in
            group.addTask { try await Task.sleep(for:.seconds(timeout));throw PairingTransportFailure.timedOut }
            for url in direct.prefix(9) where URLComponents(string:url)?.host?.hasPrefix("169.254.") != true {
                group.addTask { try? await PairingTLSProbe.verifiedWhileDiscovering(url,fingerprint:pair.info.fingerprint,timeout:timeout) }
            }
            if let wifi {
                group.addTask {
                    try? await wifi.verifiedEndpoint(fingerprint:pair.info.fingerprint,timeout:timeout)
                }
            }
            for try await endpoint in group {
                if let endpoint { group.cancelAll();return endpoint }
            }
            return nil
        }
    }

    private func attachmentUpload(using pair: PairedMac,size: Int?) async throws -> (endpoint:String?,timeout:TimeInterval?,transport:String?) {
        guard let size else { return (nil,nil,nil) }
        prepareAttachmentTransfer()
        // A megabyte on BLE can take over a minute. Allow a full nearby Wi-Fi
        // discovery cycle for large uploads, even on a cold start.
        let discoveryTimeout:TimeInterval = size >= 1_048_576 ? 12 : 4
        let endpoint = pair.transport == "bluetooth" ? await fasterAttachmentEndpoint(pair,timeout:discoveryTimeout) : nil
        try Task.checkCancellation()
        var transport = pair.transport
        if let endpoint {
            let wireless = await wifiRelay?.ownsEndpoint(endpoint) ?? false
            transport = wireless ? "wifi" : "direct"
        }
        if transport == "direct", PairInfo.isTailscale(endpoint ?? sessionEndpoint) { transport="tailscale" }
        // Bluetooth takes longer to transfer the same bytes than a direct connection.
        let timeout = transport == "bluetooth" ? max(120,TimeInterval(size)/12_288) : 120
        return (endpoint,timeout,transport)
    }

    func flushChatMessages(only id:String?=nil) async {
        guard online,!chatSubmitting,let pair=paired else {return}
        let ready = currentChatQueue.filter {
            (id==nil || id==$0.id) && $0.lastError.isEmpty && (chatRetryAfter[$0.id] ?? .distantPast) <= Date()
        }
        guard !ready.isEmpty else { return }
        chatSubmitting=true
        defer {
            sendingChatID=nil;chatUploadTransport=nil;chatSubmitting=false
            if paired?.transport == "bluetooth", !flushing { suspendIdleUploadWiFi() }
        }
        var changed=false
        for pending in ready {
            if chatSnapshot?.id==pending.chatID && chatSnapshot?.running==true {continue}
            let files = pending.files
            do {
                if !files.isEmpty, !chatAttachmentsAvailable {
                    chatNotice="更新电脑端后会继续发送待发附件。"
                    continue
                }
                if files.count>1, !multiAttachmentsAvailable {
                    chatNotice="请更新电脑端以发送多个附件。"
                    continue
                }
                sendingChatID = pending.id
                chatUploadTransport = nil
                defer { sendingChatID=nil;chatUploadTransport=nil }
                var body:[String:Any]=["request_id":pending.id,"text":pending.text]
                let upload = try await attachmentUpload(using:pair,size:files.isEmpty ? nil : files.reduce(0) { $0 + $1.data.count })
                if let file=files.first {
                    chatUploadTransport = upload.transport
                    pairingDiagnostic("chat-attachment-upload-start-"+(chatUploadTransport ?? "direct"))
                    if files.count==1 { body["attachment"]=file.payload }
                    else { body["attachments"]=files.map(\.payload) }
                }
                let value=try await request(chatPath(pending.chatID)+"/messages",body:body,using:pair,timeout:upload.timeout,endpoint:upload.endpoint,uploadKey:files.isEmpty ? nil : pending.id)
                guard value["accepted"] as? Bool==true else {throw URLError(.cannotParseResponse)}
                try persistChatQueue(pendingChatMessages.filter {$0.id != pending.id});changed=true
                chatRetryAfter[pending.id] = nil
                if !files.isEmpty { pairingDiagnostic("chat-attachment-upload-accepted") }
            } catch {
                if Task.isCancelled {return}
                let ns=error as NSError
                if !files.isEmpty { pairingDiagnostic("chat-attachment-upload-interrupted",error:error) }
                if ns.domain == NSURLErrorDomain {
                    chatRetryAfter[pending.id] = Date().addingTimeInterval(10)
                    return
                }
                if ns.domain=="Companion",ns.code != 409 {
                    var messages=pendingChatMessages
                    if let index=messages.firstIndex(where:{$0.id==pending.id}) {messages[index].lastError=error.localizedDescription;try? persistChatQueue(messages)}
                }
                if ns.domain == "MobileModelPrivacy" {chatNotice=error.localizedDescription;return}
                if ns.domain != "Companion" {return}
            }
        }
        if changed {chatNotice="";await syncSelectedChat()}
    }
    func stopChatAnswer(_ message:ChatMessage) async {
        guard online else {chatNotice="连接电脑后才能停止回答";return}
        do {_ = try await request(chatPath(selectedChatID)+"/stop",body:["message_id":message.id]);await syncSelectedChat()}
        catch {chatNotice=error.localizedDescription}
    }
    private func acceptEditedItem(_ value:[String:Any]) -> [String:Any] {
        let item=value["item"] as? [String:Any] ?? [:],record=Record(value["item"] as? [String:Any] ?? [:])
        libraryCache?.replace(record)
        if let index=records.firstIndex(where:{$0.id==record.id}) {records[index]=record}
        if let cache=libraryCache {try? cache.save(to:libraryCacheURL)}
        return item
    }
    func saveMetadata(_ id:String,title:String,tags:[String],updated:String,workspace:String) async throws -> [String:Any] {
        guard workspace==workspaceID,candidate==nil else {throw CancellationError()}
        let value=try await request("/items/"+id+"/metadata",body:["title":title,"tags":tags,"expected_updated":updated])
        return acceptEditedItem(value)
    }
    @Published private(set) var recordAppends: [RecordAppendKey:RecordAppend] = [:]

    func stageAppend(_ key: RecordAppendKey, name: String, data: Data) {
        guard workspaceID == key.workspace, recordAppends[key]?.attempt == nil else { return }
        prepareAttachmentTransfer()
        recordAppends[key] = RecordAppend(name:name,data:data)
    }

    func clearAppend(_ key: RecordAppendKey) {
        guard recordAppends[key]?.attempt == nil else { return }
        recordAppends[key] = nil
    }

    func submitAppend(_ key: RecordAppendKey, updated: String) {
        guard workspaceID == key.workspace, var draft = recordAppends[key],
              draft.attempt == nil, let data = draft.data else { return }
        let attempt = UUID()
        draft.attempt = attempt
        draft.sent = 0
        draft.total = 0
        draft.failure = ""
        recordAppends[key] = draft
        activeWrites += 1
        Task {
            defer { activeWrites -= 1 }
            do {
                let item = try await addAttachment(key.record,name:draft.name,data:data,updated:updated,
                                                   requestID:draft.requestID,workspace:key.workspace) { sent,total in
                    Task { @MainActor in
                        guard var current = self.recordAppends[key], current.attempt == attempt else { return }
                        current.sent = max(current.sent,sent)
                        current.total = total
                        self.recordAppends[key] = current
                    }
                }
                draft.data = nil
                draft.result = item
            } catch {
                draft.failure = error.localizedDescription
            }
            draft.attempt = nil
            recordAppends[key] = draft
        }
    }

    private func addAttachment(_ id:String,name:String,data:Data,updated:String,requestID:String,workspace:String,
                       progress:@escaping @Sendable (Int64,Int64)->Void) async throws -> [String:Any] {
        guard workspace==workspaceID,candidate==nil,let pair=paired else {throw CancellationError()}
        let route = try await attachmentUpload(using:pair,size:data.count)
        defer { if pair.transport=="bluetooth", !chatSubmitting, !flushing { suspendIdleUploadWiFi() } }
        guard workspace==workspaceID,candidate==nil else {throw CancellationError()}
        let sender = AttachmentSendProgress(fingerprint:pair.info.fingerprint,report:progress)
        let value=try await request("/items/"+id+"/attachments",body:["filename":name,"data":data,"expected_updated":updated,"request_id":requestID],using:pair,timeout:route.timeout,endpoint:route.endpoint,sent:sender)
        return acceptEditedItem(value)
    }
    // Foreground transfers cannot survive process termination. Sweep once, before
    // this process creates any staging folders, so concurrent downloads stay safe.
    private static let attachmentCacheRoot:URL = {
        let fm=FileManager.default
        let root=fm.urls(for:.cachesDirectory,in:.userDomainMask)[0].appendingPathComponent("phone-attachments",isDirectory:true)
        for entry in (try? fm.contentsOfDirectory(at:root,includingPropertiesForKeys:nil)) ?? [] {
            let name=entry.lastPathComponent
            if name.hasPrefix(".pending-"), UUID(uuidString:String(name.dropFirst(".pending-".count))) != nil {
                try? fm.removeItem(at:entry)
            }
        }
        return root
    }()
    private var attachmentCacheFolder:URL {Self.attachmentCacheRoot}
    func downloadAttachment(_ path:String,name:String,version:String,workspace:String,originalSize:Int64?=nil,progress:@escaping @Sendable(Int64,Int64)->Void) async throws -> URL {
        guard workspace==workspaceID,candidate==nil else {throw CancellationError()}
        guard let pair=paired,path.hasPrefix("/items/") else {throw URLError(.badURL)}
        activeWrites += 1;defer {activeWrites -= 1}
        let key=SHA256.hash(data:Data((pair.info.server_id+pair.info.fingerprint+path+version).utf8)).map {String(format:"%02x",$0)}.joined()
        let folder=attachmentCacheFolder.appendingPathComponent(key,isDirectory:true)
        let target=folder.appendingPathComponent(URL(fileURLWithPath:name).lastPathComponent)
        if FileManager.default.fileExists(atPath:target.path) {
            if try AttachmentRead.complete(target,size:originalSize) {return target}
            // Only discard a truncated cache file, never a directory or the server original.
            guard try target.resourceValues(forKeys:[.isRegularFileKey]).isRegularFile == true else {throw URLError(.badURL)}
            try FileManager.default.removeItem(at:target)
        }
        try FileManager.default.createDirectory(at:folder,withIntermediateDirectories:true)
        let staging=attachmentCacheFolder.appendingPathComponent(".pending-"+UUID().uuidString,isDirectory:true)
        try FileManager.default.createDirectory(at:staging,withIntermediateDirectories:true)
        let incoming=staging.appendingPathComponent(target.lastPathComponent)
        let generation = deviceGeneration
        func checkWorkspace() throws {
            try Task.checkCancellation()
            guard generation == deviceGeneration, workspace == workspaceID, candidate == nil,
                  paired?.credential == pair.credential, paired?.info.company_routes == pair.info.company_routes else { throw CancellationError() }
        }
        do {
            let enabled = !UserDefaults.standard.bool(forKey:"disableSmart."+pair.id)
            let manual = enabled && pair.info.company_routes == nil
                ? PairInfo.downloadRelay(UserDefaults.standard.string(forKey:"downloadRelay."+pair.id) ?? "") : nil
            let smart=enabled && pair.info.company_routes == nil && smartDesktop==pair.id
            let relay=manual ?? (smart ? syncedRelay:nil)
            var ranked:[String]=[]
            let rankEpoch=routeEpoch
            if smart && manual == nil && (originalSize ?? 0)<65536,let relay,PairInfo.isTailscale(sessionEndpoint),
               let score=routeScores[relay],score.fresh,score.rate>0,
               score.cost(originalSize ?? 32768) < (routeScores[sessionEndpoint]?.cost(originalSize ?? 32768) ?? .infinity) {
                ranked=[relay,sessionEndpoint]
            }
            if smart && manual == nil && (originalSize ?? 0)>=65536 {
                ranked=await bestDownloads(pair,relay,originalSize ?? 0)
                try checkWorkspace()
            }
            var alternate: String?
            if enabled && ranked.isEmpty && pair.transport == "bluetooth", originalSize.map({ $0 >= 65536 }) ?? false {
                prepareAttachmentTransfer()
                alternate = await fasterAttachmentEndpoint(pair,timeout:2)
            }
            try checkWorkspace()
            if ranked.isEmpty, let relay=manual, PairInfo.isTailscale(alternate ?? sessionEndpoint), relay != (alternate ?? sessionEndpoint) {
                // Only prefer an explicitly configured route after a credential-free pinned probe.
                if let verified = try? await PairingTLSProbe.verified(relay,fingerprint:pair.info.fingerprint,timeout:2) {
                    alternate = verified
                }
            }
            let primary=ranked.first ?? alternate ?? sessionEndpoint
            try await AttachmentRead.retryOnce { retry in
                try checkWorkspace()
                if retry && rankEpoch==routeEpoch {routeScores[primary] = .unavailable}
                var endpoint = retry ? (ranked.dropFirst().first ?? sessionEndpoint) : primary
                if rankEpoch != routeEpoch {endpoint=sessionEndpoint}
                if (retry && (endpoint == primary || rankEpoch != routeEpoch)) || endpoint.isEmpty {
                    progress(0,0)
                    // The main connection may have roamed while this download was active.
                    // Probe without credentials and leave chat and upload sessions untouched.
                    var routes = pair.info.probeURLs(discovered:discoveredURLs)
                    if !endpoint.isEmpty && !routes.contains(endpoint) { routes.insert(endpoint,at:0) }
                    endpoint = try await PairingTLSProbe.verifiedRoute(routes,fingerprint:pair.info.fingerprint,timeout:6)
                    try checkWorkspace()
                }
                guard let url = URL(string:endpoint+path), url.scheme == "https" else { throw URLError(.badURL) }
                var request = URLRequest(url:url)
                request.setValue("Bearer "+pair.credential,forHTTPHeaderField:"Authorization")
                let canSwitch = !retry && (ranked.count>1 || endpoint != sessionEndpoint)
                request.timeoutInterval = canSwitch ? 8:120
                let route=endpoint
                let began=Date()
                let report=originalSize != nil
                if report {downloadRoute=routeName(route,pair,relay);downloadRate=0;downloadETA=nil}
                let sent=(try? incoming.resourceValues(forKeys:[.fileSizeKey]).fileSize) ?? 0
                let transfer = AttachmentTransfer(pin:pair.info.fingerprint,destination:incoming,originalSize:originalSize,maySwitch:canSwitch) { [weak self] done,total in
                    progress(done,total)
                    guard report else {return}
                    let speed=Double(max(0,done-Int64(sent)))/max(Date().timeIntervalSince(began),0.05)
                    Task { @MainActor in
                        guard self?.workspaceID==workspace else {return}
                        self?.downloadRate=speed
                        self?.downloadETA=speed>0 ? Int(ceil(Double(total-done)/speed)):nil
                    }
                }
                _ = try await transfer.run(request)
                if let size=originalSize,size>=65536,size>Int64(sent),smart,rankEpoch==routeEpoch {
                    let elapsed=max(Date().timeIntervalSince(began),0.01)
                    routeScores[route]=DownloadScore(latency:0,rate:Double(size-Int64(sent))/elapsed)
                }
            }
            try checkWorkspace()
            try FileManager.default.createDirectory(at:folder,withIntermediateDirectories:true)
            if !FileManager.default.fileExists(atPath:target.path) {try FileManager.default.moveItem(at:incoming,to:target)}
            try? FileManager.default.removeItem(at:staging)
            // Keep completed files for repeated opens, bounded to 200 MB plus
            // the currently opened file. iOS may reclaim this cache as needed.
            let files=(try? FileManager.default.contentsOfDirectory(at:attachmentCacheFolder,includingPropertiesForKeys:[.contentModificationDateKey])) ?? []
            let ordered=files.filter {!$0.lastPathComponent.hasPrefix(".pending-")}.sorted {((try? $0.resourceValues(forKeys:[.contentModificationDateKey]).contentModificationDate) ?? .distantPast) > ((try? $1.resourceValues(forKeys:[.contentModificationDateKey]).contentModificationDate) ?? .distantPast)}
            var kept=0
            for entry in [folder]+ordered.filter({$0 != folder}) {
                let children=(try? FileManager.default.contentsOfDirectory(at:entry,includingPropertiesForKeys:[.fileSizeKey])) ?? []
                let size=children.reduce(0) {$0+((try? $1.resourceValues(forKeys:[.fileSizeKey]).fileSize) ?? 0)}
                if kept+size>200*1024*1024 && entry != folder {try? FileManager.default.removeItem(at:entry)} else {kept+=size}
            }
            return target
        } catch {try? FileManager.default.removeItem(at:staging);throw error}
    }
    func detail(_ id: String,workspace:String) async throws -> [String:Any] { guard workspace==workspaceID,candidate==nil else {throw CancellationError()};let response = try await request("/items/"+id);return response["item"] as? [String:Any] ?? [:] }
    func disconnect() { if let pair=paired {removeComputer(pair.id)} }
}

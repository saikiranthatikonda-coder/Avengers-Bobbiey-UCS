import XCTest
@testable import BUCS

/// The phone's own forecast against the PC's, from the same saved answer. The same cases as SkyTest.java.
final class SkyTests: XCTestCase {
    func testTheSameWeatherAsThePc() throws {
        let j = J(data: try Data(contentsOf: XCTUnwrap(Bundle(for: SkyTests.self).url(forResource: "sky", withExtension: "json")))), w = j["want"].list.map(\.str)
        let s = try XCTUnwrap(Sky.read(j["csv"].str, 18.52, 73.86, 1798699200, 19800)), d = try XCTUnwrap(s.days.first)
        let all: [(Double, Int)] = [(s.temp, 0), (s.feels, 1), (s.humidity, 2), (s.wind, 3), (Double(s.code), 4), (d.high, 6), (d.low, 7), (Double(d.code), 8), (Double(d.chance), 9)]
        for (got, i) in all { XCTAssertEqual(got, try XCTUnwrap(Double(w[i])), accuracy: i == 2 ? 0.51 : 0.051, "figure \(i)") }
        func min(_ hm: String) -> Int { let p = hm.split(separator: ":").compactMap { Int($0) }; return p.count == 2 ? p[0] * 60 + p[1] : -99 }
        XCTAssertEqual(d.date, w[5]); XCTAssertLessThanOrEqual(abs(min(d.up) - min(w[10])), 1); XCTAssertLessThanOrEqual(abs(min(d.down) - min(w[11])), 1); XCTAssertEqual(s.days.count, 2)      // the saved table covers 51 hours
        let q = try XCTUnwrap(Sky.index(j["air"].str, 1798720200)); XCTAssertTrue((150...200).contains(q), "\(q)")
        for x in ["", "time (UTC),latitude", "<html>"] { XCTAssertNil(Sky.read(x, 1, 1, 1, 0)); XCTAssertNil(Sky.index(x, 1)) }
        XCTAssertEqual([Sky.us(9), Sky.us(900)], [50, 500])
        XCTAssertTrue(Sky.url(18.52, 73.86, 1798699200, 19800).contains("(18.0):1:(19.0)%5D%5B(73.5):1:(74.5)"))
    }
    /// London (all figures) and Bengaluru (no humidity, no amounts of rain, only the rest of today), against the same line as SkyTest.java.
    func testTheSecondSource() throws {
        let j = J(data: try Data(contentsOf: XCTUnwrap(Bundle(for: SkyTests.self).url(forResource: "sky", withExtension: "json"))))
        for (i, p) in [(51.5, -0.1, 0), (13.0, 77.6, 19800)].enumerated() {
            let s = try XCTUnwrap(Sky.second(j["second"][i].str, p.0, p.1, 1798718400, p.2)); func r(_ v: Double) -> String { "\(Int((v + 0.5).rounded(.down)))" }
            let got = [s.from.replacingOccurrences(of: " ", with: "_"), "\(s.rest)", "\(s.days.count)", "\(s.code)", r(s.temp), r(s.humidity), r(s.feels), r(s.wind)] + s.days.map { "\($0.date.suffix(2))/\($0.code)/\(r($0.high))/\(r($0.low))/\($0.chance)" }
            XCTAssertEqual(got.joined(separator: " "), j["want2"][i].str)
        }
        for x in ["", "{}", "{\"detail\":\"No sources match your criteria\"}"] { XCTAssertNil(Sky.second(x, 1, 1, 1, 0)) }
        XCTAssertTrue(Sky.secondUrl(13.04, 77.58, 1798718400, 19800).contains("lat=13.0&lon=77.6&date=2026-12-30T18:30:00Z&last_date=2027-01-06T18:30:00Z&"))
    }
}

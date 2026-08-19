"""Pydantic data models for the 3GPP MCP server."""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field

# Known 3GPP series with human-readable descriptions
SERIES_INFO: dict[str, dict[str, str]] = {
    "01_series": {
        "name": "GSMApp",
        "description": "Generic Access Network (GAN) Services; GSM Application Part",
    },
    "02_series": {
        "name": "System",
        "description": "System architecture definitions, roaming, and overall system description",
    },
    "03_series": {
        "name": "Radio",
        "description": "Radio subsystem - frequency allocation, channel coding, multiple access",
    },
    "04_series": {
        "name": "TRAU",
        "description": "Transcoder and Rate Adaptation Unit functions",
    },
    "05_series": {
        "name": "Radio Access Networks",
        "description": "Radio Access Networks (RAN) architecture and interfaces",
    },
    "06_series": {
        "name": "Terminal",
        "description": "Terminal adaptation and terminal-related protocols",
    },
    "07_series": {
        "name": "Core Network / Terminals",
        "description": "Core network and terminal protocols; LTE protocol stack",
    },
    "08_series": {
        "name": "Visitor Location Register",
        "description": "Visitor Location Register (VLR) - GSM database functions",
    },
    "09_series": {
        "name": "System Aspects",
        "description": "System aspects - numbering, addressing, identification",
    },
    "10_series": {
        "name": "Conformance Testing",
        "description": "Conformance testing specifications",
    },
    "11_series": {
        "name": "Mobile Equipment",
        "description": "Mobile equipment applications - SIM/usim card functions",
    },
    "12_series": {
        "name": "Multi-mode Terminal",
        "description": "Multi-mode terminal (MMT) protocols and functions",
    },
    "13_series": {
        "name": "3GPP Portals",
        "description": "3GPP technical specifications portals and documentation",
    },
    "14_series": {
        "name": "Service Aspects",
        "description": "Service aspects - telecommunication services",
    },
    "15_series": {
        "name": "Spectrum & SM",
        "description": "Spectrum considerations and spectrum sharing",
    },
    "16_series": {
        "name": "UTRSA",
        "description": "UTRSA - UMTS Terminal Adaptation",
    },
    "17_series": {
        "name": "IMS",
        "description": "IP Multimedia Subsystem (IMS) - speech calling",
    },
    "18_series": {
        "name": "MDT",
        "description": "Minimisation of Drive Tests (MDT)",
    },
    "19_series": {
        "name": "UICC",
        "description": "UICC terminal applications and interfaces",
    },
    "20_series": {
        "name": "TCTI",
        "description": "Telephony Call Text Interface",
    },
    "21_series": {
        "name": "OMA",
        "description": "OMA (Open Mobile Alliance) related specifications",
    },
    "22_series": {
        "name": "Service Requirements",
        "description": "Service requirements for 3GPP systems",
    },
    "23_series": {
        "name": "Core Network / 5GS",
        "description": (
            "Core network and 5G System (5GS) architecture, procedures, and signaling. "
            "Key specs: 23.002 (architecture), 23.501 (system description), "
            "23.502 (procedures), 23.003 (numbering/addressing)"
        ),
    },
    "24_series": {
        "name": "NAS Protocols",
        "description": "NAS protocols - CS domain (24.008), PS domain (24.008), IMS (24.229), 5G NAS (24.501)",
    },
    "26_series": {
        "name": "Shared Spectrum",
        "description": "Shared spectrum access and CBRS (Citizens Broadband Radio Service)",
    },
    "27_series": {
        "name": "Radio Measurement",
        "description": "Radio subsystem - measurement characteristics",
    },
    "28_series": {
        "name": "Management & Provisioning",
        "description": (
            "Management and provisioning - OAM, charging, performance monitoring. "
            "Key specs: 28.501 (management), 28.502 (charging), 28.521 (KPIs)"
        ),
    },
    "29_series": {
        "name": "Core Network / Diameter / GTP",
        "description": "Core network node interfaces - Diameter, GTP, SIP - includes 29.002 (GTP), 29.272 (GTP-C for LTE)",
    },
    "30_series": {
        "name": "RF Integration",
        "description": "RF integration scenarios and coexistence",
    },
    "31_series": {
        "name": "RF Compatibility",
        "description": "Radio compatibility - basic performance, SAR, RF exposure",
    },
    "32_series": {
        "name": "Operation & Maintenance",
        "description": "Operation and maintenance - SMF, logging, alarm reporting",
    },
    "33_series": {
        "name": "Security",
        "description": "Security - authentication, key management, privacy - includes 33.401 (5G security architecture)",
    },
    "34_series": {
        "name": "LTE UE Conformance",
        "description": "LTE user equipment conformance testing",
    },
    "35_series": {
        "name": "UE Security",
        "description": "User equipment security - authentication and key agreement tests",
    },
    "36_series": {
        "name": "NR Conformance",
        "description": "5G NR user equipment conformance testing",
    },
    "37_series": {
        "name": "Multi-radio / Coexistence",
        "description": "Multi-radio deployment and coexistence - carrier aggregation, NR-WLAN interworking",
    },
    "38_series": {
        "name": "NR / 5G Radio",
        "description": (
            "5G New Radio (NR) physical layers and channels. "
            "Key specs: 38.101 (UE RF), 38.104 (BS RF), 38.211-214 (physical channels), "
            "38.300 (NR overall)"
        ),
    },
    "39_series": {
        "name": "Uplink / IoT",
        "description": "Uplink enhancements and IoT-related radio features",
    },
    "40_series": {
        "name": "Uu Interface",
        "description": "Uu interface protocol layers",
    },
    "41_series": {
        "name": "Spectrum",
        "description": "Spectrum considerations for NR",
    },
    "42_series": {
        "name": "Unlicensed",
        "description": "Unlicensed spectrum - LTE-LAA, NR-U in unlicensed bands",
    },
    "43_series": {
        "name": "Coexistence",
        "description": "Radio resource sharing and coexistence in NR",
    },
    "44_series": {
        "name": "NR Relays",
        "description": "NR relay node functionality",
    },
    "45_series": {
        "name": "NR MAC/PHY",
        "description": "NR medium access control and physical layer - includes 38.300 series",
    },
    "46_series": {
        "name": "NR Higher Layers",
        "description": "NR RRC and higher layer protocols",
    },
    "47_series": {
        "name": "NR Split NG-U",
        "description": "NR user plane split between gNB-CU and gNB-DU",
    },
    "48_series": {
        "name": "NR Xn/XnD",
        "description": "NR Xn interface user and control plane protocols",
    },
    "49_series": {
        "name": "NR NG",
        "description": "NR NG interface - N2 (control), N3 (user) protocols",
    },
    "50_series": {
        "name": "NR LPP",
        "description": "NR Location Protocol (LPP) for positioning",
    },
    "51_series": {
        "name": "NR V2X",
        "description": "NR Vehicle-to-Everything (V2X) communication",
    },
    "52_series": {
        "name": "NR Sidelink",
        "description": "NR sidelink communication for direct device-to-device",
    },
    "53_series": {
        "name": "NR PDCP/RLC/MAC",
        "description": "NR PDCP, RLC, MAC layer protocols",
    },
    "54_series": {
        "name": "NR Power",
        "description": "NR power control and transmission",
    },
    "55_series": {
        "name": "NR Non-terrestrial",
        "description": "NR non-terrestrial networks (NTN) - satellite",
    },
    "56_series": {
        "name": "NR PUSCH",
        "description": "NR Physical Uplink Shared Channel procedures",
    },
    "57_series": {
        "name": "NR FR2",
        "description": "NR Frequency Range 2 (mmWave) specifications",
    },
    "58_series": {
        "name": "NR Synchronization",
        "description": "NR synchronization signal and timing procedures",
    },
    "59_series": {
        "name": "NR CSI",
        "description": "NR Channel State Information reporting",
    },
    "60_series": {
        "name": "NR CSI Acquisition",
        "description": "NR CSI acquisition and feedback procedures",
    },
    "61_series": {
        "name": "NR Location",
        "description": "NR positioning and location services",
    },
    "62_series": {
        "name": "NR TSN",
        "description": "NR Time-Sensitive Networking (TSN) interworking",
    },
    "63_series": {
        "name": "NR PDSCH",
        "description": "NR Physical Downlink Shared Channel procedures",
    },
    "64_series": {
        "name": "NR SRS",
        "description": "NR Sounding Reference Signal specifications",
    },
    "65_series": {
        "name": "NR FR1",
        "description": "NR Frequency Range 1 (sub-6 GHz) specifications",
    },
    "66_series": {
        "name": "NR UE Procedures",
        "description": "NR UE procedures and behavior",
    },
    "67_series": {
        "name": "NR Beam",
        "description": "NR beam management and beamforming",
    },
    "68_series": {
        "name": "NR DRX",
        "description": "NR Discontinuous Reception (DRX) procedures",
    },
    "69_series": {
        "name": "NR HARQ",
        "description": "NR Hybrid Automatic Repeat Request procedures",
    },
    "70_series": {
        "name": "NR PUCCH",
        "description": "NR Physical Uplink Control Channel specifications",
    },
    "71_series": {
        "name": "NR PSCCH",
        "description": "NR Physical Sidelink Control Channel",
    },
    "72_series": {
        "name": "NR PSSCH",
        "description": "NR Physical Sidelink Shared Channel",
    },
    "73_series": {
        "name": "NR PSSCH",
        "description": "NR Physical Sidelink Shared Channel procedures",
    },
    "74_series": {
        "name": "NR Smart Antenna",
        "description": "NR smart antenna and MIMO procedures",
    },
    "75_series": {
        "name": "NR Multi-carrier",
        "description": "NR multi-carrier and bandwidth part procedures",
    },
    "76_series": {
        "name": "NR FR2-2",
        "description": "NR Frequency Range 2 beyond 52.6 GHz",
    },
    "77_series": {
        "name": "NR FR3",
        "description": "NR Frequency Range 3 (mid-band 7-24 GHz)",
    },
}


class ReleaseStatus(StrEnum):
    FROZEN = "frozen"
    OPEN = "open"


class SpecInfo(BaseModel):
    """Metadata about a 3GPP specification."""

    spec_number: str = Field(description="e.g. '23.501'")
    series: str = Field(description="e.g. '23_series'")
    release: str = Field(description="Release number, e.g. '18'")
    version_encoded: str = Field(description="Base-36 encoded version, e.g. 'ic0'")
    filename: str = Field(description="Full filename, e.g. '23501-ic0.zip'")
    download_date: str | None = Field(None, description="ISO timestamp of last download")
    file_size_bytes: int | None = Field(None, description="Size of cached file in bytes")

    @property
    def full_spec_name(self) -> str:
        return f"TS {self.spec_number}"


class VersionEncoding(BaseModel):
    """Represents a 3GPP spec version with its encoded form.

    The encoding uses base-36 characters. The first character encodes
    the release number, the second encodes the technical version,
    and the third encodes the revision.

    Examples:
        v18.2.0 -> ic0 (i=18, c=12, 0=0)
        v18.4.0 -> id0 (i=18, d=13, 0=0)
        v17.16.0 -> hg0 (h=17, g=16, 0=0)
        v8.37.0 -> 083700 (6-char decimal format)
    """

    release: int = Field(description="Release number, e.g. 18")
    technical_version: int = Field(description="Technical version number")
    revision: int = Field(description="Revision number")
    encoded: str = Field(description="Base-36 encoded version string")
    spec_number: str = Field(
        default="", description="Spec number without dot, e.g. '23501'"
    )

    @property
    def filename(self) -> str:
        """Get the full filename for this version."""
        num = self.spec_number if self.spec_number else ""
        return f"{num}-{self.encoded}.zip"

    def build_url(self, release: str, series: str) -> str:
        """Build the full 3GPP FTP URL for this version.

        Args:
            release: Release number string, e.g. "18"
            series: Series folder, e.g. "23_series"

        Returns:
            Full URL to the .zip file
        """
        return (
            f"https://www.3gpp.org/ftp/Specs/latest/Rel-{release}"
            f"/{series}/{self.filename}"
        )


def get_series(spec_number: str) -> str:
    """Extract the series folder from a spec number.

    Args:
        spec_number: e.g. "23.501"

    Returns:
        e.g. "23_series"
    """
    prefix = spec_number.split(".")[0]
    return f"{prefix}_series"


def build_spec_url(spec_number: str, release: str, version_encoded: str) -> str:
    """Build the full 3GPP FTP URL for a spec.

    Args:
        spec_number: e.g. "23.501"
        release: e.g. "18"
        version_encoded: e.g. "ic0"

    Returns:
        Full URL to the .zip file
    """
    series = get_series(spec_number)
    number_without_dot = spec_number.replace(".", "")
    filename = f"{number_without_dot}-{version_encoded}.zip"
    return f"https://www.3gpp.org/ftp/Specs/latest/Rel-{release}/{series}/{filename}"


class CacheEntry(BaseModel):
    """Represents a cached spec file entry."""

    spec_number: str
    series: str
    release: str
    version_encoded: str
    filename: str
    local_path: str
    downloaded_at: str
    file_size_bytes: int


class SearchResponse(BaseModel):
    """Response from searching within a spec."""

    spec_number: str
    release: str
    version_encoded: str
    query: str
    matches: list[dict[str, Any]] = Field(default_factory=list)
    total_matches: int = 0


class ListSpecsResponse(BaseModel):
    """Response from listing available specs."""

    series: str
    release: str
    specs: list[SpecInfo] = Field(default_factory=list)

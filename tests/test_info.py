# =====================================================================
# Project Positronic — Polytemporal Cognitive Engram Memory Substrate
# Copyright (C) 2026 Shing Wong. All Rights Reserved.
# =====================================================================
# This program is DUAL-LICENSED. You may redistribute and/or modify it 
# under the terms of the GNU Affero General Public License as published by the 
# Free Software Foundation, either version 3 of the License, or (at your 
# option) any later version.
#
# Alternatively, commercial entities, multi-tenant instances, and Managed 
# Service Providers (MSPs) may utilize this program under a separate, 
# proprietary Commercial License Waiver issued directly by the copyright 
# holder, completely exempt from the network-use copyleft restrictions of 
# the AGPLv3 Section 13.
#
# This program is distributed in the hope that it will be useful, but 
# WITHOUT ANY WARRANTY; without even the implied warranty of 
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the GNU 
# Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License 
# along with this program. If not, see <https://gnu.org>.
# =====================================================================

def test_info_shape():
    import tempfile

    import positronic_ai
    from positronic_ai.brains import init_brain
    from positronic_ai.ops.info import run
    with tempfile.TemporaryDirectory() as d:
        init_brain(d, "kairos", "balanced", "lexical")
        out = run(d)
        assert out["version"] == positronic_ai.__version__
        assert out["engram_tag"] == "v0.3.1"
        assert "kairos" in out["brains"]
        assert set(out["tiers"].keys()) == {"engram", "bge", "llama", "lexical"}
        assert "bge_url" in out and "bge_source" in out
        assert out["bge_source"] in ("env", "config", "unset")

def test_llm_stat_shape():
    from positronic_ai.ops.llm_stat import run
    out = run()
    assert set(out.keys()) == {
        "bge", "bge_url", "bge_source", "llama", "lexical", "engram",
        "pooling", "human"}
    assert out["bge_source"] in ("env", "config", "unset")
    assert out["pooling"] in ("cls", "unknown")
    assert "bge: " in out["human"]
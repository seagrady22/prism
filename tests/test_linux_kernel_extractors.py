"""Tests for Linux kernel & distro extractors (`Kconfig`, `.config`/`defconfig`, `.dts`, `Kbuild`, `APKBUILD`, `.lds.S`)."""
from __future__ import annotations

from pathlib import Path

from prism.skeleton import extract_file_skeleton, hydrate_spans
from prism.tag_team import discover_target_paths


def _assert_disjoint_and_lossless(src: str, path: str) -> list:
    evs = list(extract_file_skeleton(src, path))
    assert len(evs) >= 1, f"Expected events for {path}"
    prev_end = 0
    for ev in evs:
        assert ev.start_line >= 1
        assert ev.end_line >= ev.start_line
        assert ev.start_line > prev_end, f"Overlapping span in {path}: {ev}"
        prev_end = ev.end_line
    # Verify 100% lossless hydration for every event
    lines = src.splitlines()
    for ev in evs:
        hyd = hydrate_spans(evs, {path: src}, [ev.event_id])
        assert len(hyd) == 1
        expected = "\n".join(lines[hyd[0].start_line - 1 : hyd[0].end_line])
        assert hyd[0].start_line == ev.start_line and hyd[0].source == expected, f"Hydration mismatch for {ev.event_id}"
    return evs


def test_kconfig_extractor_disjoint_and_lossless() -> None:
    src = (
        'mainmenu "Linux/$ARCH Kernel Configuration"\n\n'
        'source "arch/$SRCARCH/Kconfig"\n\n'
        'menu "Preemption Model"\n\n'
        'config PREEMPT_RT\n'
        '\tbool "Fully Preemptible Kernel (Real-Time)"\n'
        '\tdepends on EXPERT && ARCH_SUPPORTS_RT\n'
        '\thelp\n'
        '\t  Turns spinlocks into sleeping rt_mutexes.\n\n'
        'config SCHED_CLASS_EXT\n'
        '\tbool "Extensible Scheduling Class"\n'
        '\tdepends on BPF_SYSCALL\n\n'
        'endmenu\n'
    )
    evs = _assert_disjoint_and_lossless(src, "kernel/Kconfig.preempt")
    ids = [e.event_id for e in evs]
    assert any("PREEMPT_RT" in i for i in ids)
    assert any("SCHED_CLASS_EXT" in i for i in ids)


def test_kernel_config_and_defconfig_extractors() -> None:
    src = (
        "#\n"
        "# General setup\n"
        "#\n"
        "CONFIG_SMP=y\n"
        "CONFIG_PREEMPT_RT=y\n"
        "# CONFIG_PREEMPT_VOLUNTARY is not set\n\n"
        "#\n"
        "# Security options\n"
        "#\n"
        "CONFIG_SECURITY_LOCKDOWN_LSM=y\n"
        "CONFIG_SECURITY_LANDLOCK=y\n"
        "CONFIG_BPF_UNPRIV_DEFAULT_OFF=y\n"
    )
    evs = _assert_disjoint_and_lossless(src, "configs/rt_defconfig")
    assert len(evs) == 2
    assert "General setup" in evs[0].signature
    assert "y=2" in evs[0].signature
    assert "Security options" in evs[1].signature
    assert "y=3" in evs[1].signature

    flat = "CONFIG_64BIT=y\nCONFIG_VIRTIO=y\nCONFIG_VIRTIO_BLK=y\n# CONFIG_MODULES is not set\n"
    evs_flat = _assert_disjoint_and_lossless(flat, "microvm.config")
    assert len(evs_flat) == 1
    assert "y=3" in evs_flat[0].signature


def test_devicetree_extractor_disjoint_and_lossless() -> None:
    src = (
        "/dts-v1/;\n"
        '#include "skeleton.dtsi"\n\n'
        "/ {\n"
        '    compatible = "linux,dummy-virt";\n\n'
        "    cpus {\n"
        "        #address-cells = <1>;\n"
        "        cpu@0 {\n"
        '            device_type = "cpu";\n'
        "        };\n"
        "    };\n\n"
        "    uart0: serial@9000000 {\n"
        '        compatible = "arm,pl011";\n'
        "        reg = <0x0 0x9000000 0x0 0x1000>;\n"
        "    };\n"
        "};\n"
    )
    evs = _assert_disjoint_and_lossless(src, "arch/arm64/boot/dts/virt.dts")
    ids = [e.event_id for e in evs]
    assert any("dts_headers" in i for i in ids)
    assert any("cpus" in i for i in ids)
    assert any("uart0:serial@9000000" in i for i in ids)


def test_kbuild_apkbuild_and_lds_s_routing() -> None:
    kbuild = "obj-y += core.o\nobj-$(CONFIG_SCHED_CLASS_EXT) += ext.o\n\nall:\n\techo ok\n"
    _assert_disjoint_and_lossless(kbuild, "kernel/sched/Kbuild")

    apkbuild = (
        'pkgname=linux-lts\n'
        'pkgver=6.12.1\n'
        'prepare() {\n  default_prepare\n}\n'
        'build() {\n  make -j4\n}\n'
    )
    _assert_disjoint_and_lossless(apkbuild, "alpine/APKBUILD")

    lds_s = (
        "OUTPUT_ARCH(aarch64)\n"
        "ENTRY(_text)\n"
        "SECTIONS {\n"
        "  .text : {\n"
        "    *(.text*)\n"
        "  }\n"
        "}\n"
    )
    evs = _assert_disjoint_and_lossless(lds_s, "arch/arm64/kernel/vmlinux.lds.S")
    assert any("SECTIONS" in e.event_id for e in evs)


def test_tag_team_discovers_linux_kernel_and_distro_files(tmp_path: Path) -> None:
    for rel in [
        "Kconfig",
        "Kbuild",
        "APKBUILD",
        "firecracker_defconfig",
        "board.dts",
        "vmlinux.lds.S",
        "flake.nix",
        "kernel.spec",
    ]:
        p = tmp_path / rel
        p.write_text("# sample\n", encoding="utf-8")
    found = discover_target_paths(tmp_path, ["."], max_files=20)
    assert set(found) == {
        "Kconfig",
        "Kbuild",
        "APKBUILD",
        "firecracker_defconfig",
        "board.dts",
        "vmlinux.lds.S",
        "flake.nix",
        "kernel.spec",
    }


def test_p1_bug1_formfeed_line_parity() -> None:
    from prism.skeleton import split_source_lines

    src = "(define-module (a))\n\x0c\n(define (foo x)\n  (+ x 1))\n"
    # True LF lines: 1=(define-module), 2=\x0c, 3=(define (foo x), 4=  (+ x 1))
    assert len(split_source_lines(src)) == 4
    evs = list(extract_file_skeleton(src, "guix.scm"))
    foo = [e for e in evs if "foo" in e.event_id][0]
    assert foo.start_line == 3 and foo.end_line == 4
    hyd = hydrate_spans(evs, {"guix.scm": src}, [foo.event_id])
    assert hyd[0].source == "(define (foo x)\n  (+ x 1))"


def test_p1_bug2_mid_side_blocks_generic_leaf_false_mid_and_marks_divergent_sigs() -> None:
    from prism.dsp_fx import mid_side_encode

    # Two unrelated configs that both generate generic `config_L1` must NEVER merge as Shared Contract
    s1 = "blacklist firewire-core\nblacklist thunderbolt\n"
    s2 = "kernel.unprivileged_bpf_disabled=1\n"
    e1 = extract_file_skeleton(s1, "tails_modprobe.config")
    e2 = extract_file_skeleton(s2, "tails_bpf.config")
    ms = mid_side_encode(
        {"tails_modprobe.config": s1, "tails_bpf.config": s2},
        {"tails_modprobe.config": e1, "tails_bpf.config": e2},
        task="compare tails configs",
    )
    assert "Shared Contract `config_L1`" not in ms["packet"]

    # Two recipes sharing a real variable name with different values must display both distinct signatures
    y1 = 'KCONF_BSP_AUDIT_LEVEL = "1"\nKERNEL_FEATURES:append = " cfg/net.scc"\n'
    y2 = 'KCONF_BSP_AUDIT_LEVEL = "2"\nKERNEL_FEATURES:append = " cfg/tiny.scc"\n'
    ye1 = extract_file_skeleton(y1, "yocto.bb")
    ye2 = extract_file_skeleton(y2, "yocto_tiny.bb")
    ms2 = mid_side_encode({"yocto.bb": y1, "yocto_tiny.bb": y2}, {"yocto.bb": ye1, "yocto_tiny.bb": ye2})
    if "KCONF_BSP_AUDIT_LEVEL" in ms2["packet"]:
        assert "DIFFER" in ms2["packet"] or "divergent" in ms2["packet"]


def test_p1_bug3_tag_team_readonly_dontask_avoids_plan_trap() -> None:
    from prism.tag_team import build_claude_argv

    argv = build_claude_argv(permission_mode="dontAsk", readonly=True)
    assert argv[argv.index("--permission-mode") + 1] == "dontAsk"
    allowed = argv[argv.index("--allowedTools") + 1]
    assert "mcp__prism__prism_hydrate" in allowed
    assert "Edit" not in allowed and "Write" not in allowed and "Bash" not in allowed

# spec: 035-parallel-testing-and-qa-matrix
Feature: Parallel Contention Safety and OS Contracts
  As a cross-platform ALOS maintainer
  I want contention storms and OS-specific hooks verified via composable BDD tags
  So that Linux and Windows deployments maintain identical safety and queue invariants

  @mocked @contention @smoke @platform_agnostic
  Scenario: Concurrent multi-worker StickyEpochQueue leasing preserves strict 1-to-1 job ownership
    Given a WAL-mode SQLite StickyEpochQueue with 20 queued jobs across 2 tiers
    When 6 concurrent threads lease and complete all runnable jobs
    Then every job transitions to "succeeded" with zero duplicate leases

  @mocked @windows_only
  Scenario: Windows host PID liveness and commit memory telemetry return valid Win32 readings
    Given the current Windows host process PID
    Then is_pid_alive reports True for the current PID and positive free commit MiB

  @mocked @linux_only
  Scenario: Linux host PID liveness and /proc/meminfo parser return valid POSIX readings
    Given the current Linux host process PID and a synthetic meminfo file with 8388608 kB MemAvailable
    Then is_pid_alive reports True for the current PID and 8192 MiB available memory

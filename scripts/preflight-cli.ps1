[CmdletBinding()]
param([switch]$TransientOnly, [switch]$FixedAutoOnly, [switch]$FixedSlewVonShortOnly,
      [switch]$InputTimerOnly, [switch]$TraceOnly, [switch]$CrLedSlowRiseOnly, [switch]$TriggerOnly,
      [switch]$ProtectionOnly, [switch]$ReadbackOnly, [switch]$SequenceOnly,
      [switch]$SystemQueryOnly, [switch]$BaseOnly)

$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$cli = Join-Path $repo '.venv/Scripts/electronicload-tool.exe'
if (-not (Test-Path -LiteralPath $cli)) {
    $cli = Join-Path $repo '.venv/bin/electronicload-tool'
}

function Invoke-PreflightCli {
    param([string[]]$CommandArgs, [int]$ExpectedExit = 0)

    $output = & $cli @CommandArgs --json
    if ($LASTEXITCODE -ne $ExpectedExit) {
        throw "$($CommandArgs[0]) returned exit $LASTEXITCODE; expected $ExpectedExit."
    }
    return ($output -join "`n") | ConvertFrom-Json
}

try {
    if (@($TransientOnly, $FixedAutoOnly, $FixedSlewVonShortOnly, $InputTimerOnly, $TraceOnly, $CrLedSlowRiseOnly, $TriggerOnly, $ProtectionOnly, $ReadbackOnly, $SequenceOnly, $SystemQueryOnly, $BaseOnly |
            Where-Object { $_ }).Count -gt 1) {
        throw 'Select only one focused preflight switch.'
    }
    if (-not (Test-Path -LiteralPath $cli)) {
        throw 'Sync the repository .venv with uv before running preflight.'
    }
    if ($SystemQueryOnly) {
        $asrl = @('--resource','ASRL999::INSTR','--validation-connection','asrl')
        foreach ($command in @('scpi-version','display-mode','error')) {
            $options = @($command,'--dry-run')
            $usb = Invoke-PreflightCli $options
            $serial = Invoke-PreflightCli ($options + @('--hardware-validation','system-query') + $asrl)
            $serialRefused = Invoke-PreflightCli ($options + $asrl) 2
            $simulated = Invoke-PreflightCli @($command,'--simulate')
            $queries = @{'scpi-version'='SYST:VERS?';'display-mode'='DISP:MODE?';'error'='SYST:ERR?'}
            if ($usb.result.live_access -cne 'product' -or $null -ne $usb.result.validation_only -or
                $serial.result.transport -cne 'asrl' -or $serial.result.validation_only -ne $true -or
                $serial.result.live_access -cne 'blocked' -or
                $serialRefused.error.code -cne 'unsupported_live_scope' -or
                ($usb.result.queries -join ',') -cne "*IDN?,$($queries[$command])" -or
                ($serial.result.queries -join ',') -cne ($usb.result.queries -join ',') -or
                $null -ne $serial.result.max_reads -or $simulated.ok -ne $true) {
                throw "System Query preflight failed: $command."
            }
        }
        $refused = Invoke-PreflightCli (@('set-cv','--voltage','3','--range','low') + $asrl) 2
        if ($refused.error.code -cne 'unsupported_live_scope') { throw 'ASRL contributor scope was not enforced.' }
        Write-Host 'PASS: System Query and ASRL offline preflight'
        exit 0
    }
    if (-not ($TransientOnly -or $FixedAutoOnly -or $FixedSlewVonShortOnly -or $InputTimerOnly -or
        $TraceOnly -or $CrLedSlowRiseOnly -or $TriggerOnly -or $ProtectionOnly -or $ReadbackOnly -or
        $SequenceOnly -or $BaseOnly)) {
        $log = Invoke-PreflightCli @('measure-log','--dry-run','--interval-s','1','--manual-stop')
        $until = Invoke-PreflightCli @('measure-until','--simulate','--interval-s','0.01',
            '--metric','voltage','--operator','ge','--threshold','1','--window-size','3','--match-ratio','80')
        if ($log.result.hardware_access -ne $false -or $log.result.arguments.manual_stop -ne $true -or
            $log.result.measurement.max_samples -ne 1000000 -or $until.result.stop_reason -cne 'condition_met' -or
            $until.result.sample_count -ne 3 -or $until.result.retained_sample_count -ne 3 -or
            $until.result.samples_truncated -ne $false -or $until.result.condition_evaluation.matched_sample_count -ne 3) {
            throw 'Basic Workflow preflight failed.'
        }
        Write-Host 'PASS: Basic Workflow offline preflight'
    }
    if ($SequenceOnly -or -not ($TransientOnly -or $FixedAutoOnly -or $FixedSlewVonShortOnly -or
        $InputTimerOnly -or $TraceOnly -or $CrLedSlowRiseOnly -or $TriggerOnly -or
        $ProtectionOnly -or $ReadbackOnly -or $BaseOnly)) {
        $scratch = Join-Path $repo ('.tmp_tests/sequence-preflight-' + [Guid]::NewGuid())
        [void][IO.Directory]::CreateDirectory($scratch)
        $file = Join-Path $scratch 'sequence.json'
        $document = '{"version":1,"loop_count":2,"steps":[{"action":"set-cc","arguments":{"current":0.1,"range":"auto"}},{"action":"input-on","arguments":{}},{"action":"wait","arguments":{"seconds":0}},{"action":"measure","arguments":{}},{"action":"input-off","arguments":{}},{"action":"input-state","arguments":{}}]}'
        try {
            [IO.File]::WriteAllText($file, $document)
            $command = @('sequence','--file',$file)
            $plan = Invoke-PreflightCli ($command + '--dry-run')
            $simulated = Invoke-PreflightCli ($command + @('--simulate','--confirm'))
            $refused = Invoke-PreflightCli ($command + @('--simulate')) 2
            $live = Invoke-PreflightCli ($command + @('--validation-allow-pending-live-support',
                '--resource','TCPIP0::unsupported.invalid::INSTR','--confirm')) 2
            $manifest = Invoke-PreflightCli @('manifest')
            $invalid = $document.Replace('{"action":"input-state","arguments":{}}',
                '{"action":"input-on","arguments":{}}')
            [IO.File]::WriteAllText($file, $invalid)
            $precheck = Invoke-PreflightCli ($command + '--dry-run') 2
            if ($plan.result.hardware_access -ne $false -or
                $plan.result.input_on_requires_confirmation -ne $true -or
                $simulated.result.completed_steps -ne 12 -or
                $simulated.result.measurements.Count -ne 2 -or $simulated.result.input_state -cne 'OFF' -or
                $refused.error.code -cne 'confirmation_required' -or $live.error.code -cne 'invalid_resource' -or
                $manifest.commands.sequence.kind -cne 'async_job' -or
                $precheck.error.details.reason -cne 'fresh_fixed_setup_required' -or
                $precheck.error.details.step_index -ne 6) {
                throw 'Software Sequence preflight failed.'
            }
        } finally {
            Remove-Item -LiteralPath $scratch -Recurse -Force
        }
        Write-Host 'PASS: Software Sequence offline preflight'
        if ($SequenceOnly) { exit 0 }
    }
    if ($ReadbackOnly -or -not ($TransientOnly -or $FixedAutoOnly -or $FixedSlewVonShortOnly -or
        $InputTimerOnly -or $TraceOnly -or $CrLedSlowRiseOnly -or $TriggerOnly -or $ProtectionOnly -or $BaseOnly)) {
        $manifest = Invoke-PreflightCli @('manifest')
        foreach ($command in @('readback','fixed-status','fixed-slew-status','transient-status',
                                'list-status','von-status','short-status','average-status','trace-status')) {
            $scope = if ($command -eq 'trace-status') { 'trace' } else { 'readback' }
            $plan = Invoke-PreflightCli @($command,'--dry-run','--hardware-validation',$scope)
            $asrlPlan = Invoke-PreflightCli @($command,'--dry-run','--hardware-validation',$scope,
                '--resource','ASRL999::INSTR','--validation-connection','asrl')
            $simulated = Invoke-PreflightCli @($command,'--simulate')
            $refused = Invoke-PreflightCli @($command,'--validation-allow-pending-live-support',
                '--resource','TCPIP0::unsupported.invalid::INSTR') 2
            if ($manifest.commands.$command.kind -cne 'async_job' -or
                $plan.result.hardware_access -ne $false -or $plan.result.planned_writes.Count -ne 0 -or
                $asrlPlan.result.transport -cne 'asrl' -or $asrlPlan.result.planned_writes.Count -ne 0 -or
                $simulated.mode -cne 'simulate' -or $simulated.command -cne $command -or
                $refused.error.code -cne 'invalid_resource') {
                throw "Readback preflight failed: $command."
            }
        }
        Write-Host 'PASS: Readback preflight'
        if ($ReadbackOnly) { exit 0 }
    }
    if ($ProtectionOnly) {
        $manifest = Invoke-PreflightCli @('manifest')
        foreach ($command in @('protection-status','protection-set','protection-clear')) {
            if ($manifest.commands.$command.kind -cne 'async_job') { throw 'Protection Manifest command missing.' }
            $extra = @(switch ($command) {
                'protection-status' { '--events' }
                'protection-set' { '--confirm'; '--restore-defaults'; 'software-power' }
                'protection-clear' { '--confirm' }
            })
            $plan = Invoke-PreflightCli (@($command,'--dry-run') + $extra)
            $simulated = Invoke-PreflightCli (@($command,'--simulate') + $extra)
            if ($plan.result.hardware_access -ne $false -or $simulated.result.state_source -cne 'simulate') {
                throw 'Protection preview or simulation failed.'
            }
            $refused = Invoke-PreflightCli (@($command,'--validation-allow-pending-live-support',
                '--resource','TCPIP0::unsupported.invalid::INSTR') + $extra) 2
            if ($refused.error.code -cne 'invalid_resource') { throw 'Protection LIVE refusal failed.' }
        }
        Write-Host 'PASS: Protection preflight'
        exit 0
    }
    if ($TriggerOnly) {
        $manifest = Invoke-PreflightCli @('manifest')
        foreach ($command in @('trigger-configure','trigger-status')) {
            if ($manifest.commands.$command.kind -cne 'async_job') { throw 'Trigger Manifest command missing.' }
            $argsForCommand = @(if ($command -eq 'trigger-configure') {
                @('--source','TIMER','--interval-s','0.125')
            })
            $preview = Invoke-PreflightCli (@($command,'--dry-run') + $argsForCommand)
            $simulated = Invoke-PreflightCli (@($command,'--simulate') + $argsForCommand)
            if ($preview.result.hardware_access -ne $false -or $simulated.result.state_source -cne 'simulate') {
                throw 'Trigger preview or simulation failed.'
            }
            $refused = Invoke-PreflightCli (@($command,'--validation-allow-pending-live-support',
                '--resource','TCPIP0::unsupported.invalid::INSTR') + $argsForCommand) 2
            if ($refused.error.code -cne 'invalid_resource') { throw 'Trigger LIVE refusal failed.' }
        }
        Write-Host 'PASS: Trigger Setup preflight'
        exit 0
    }
    if ($CrLedSlowRiseOnly) {
        $cr = @('--resistance','50','--range','auto')
        $led = @('set-cr-led') + $cr + @('--vdrop','1.0000000000000001')
        $commands = @('set-cr-led','cr-led-status','current-slow-rise-enable',
                      'current-slow-rise-disable','current-slow-rise-status')
        foreach ($mode in @('--simulate','--dry-run')) {
            $configured = Invoke-PreflightCli ($led + $mode)
            $plain = Invoke-PreflightCli (@('set-cr') + $cr + $mode)
            if ($configured.result.range -cne 'high' -or $configured.result.led_enabled -ne $true -or
                $configured.result.vdrop_v -cne '1.0000000000000001' -or $plain.result.led_enabled -ne $false) {
                throw 'CR-LED/CR settings differ from the request.'
            }
            $enabled = Invoke-PreflightCli @('current-slow-rise-enable',$mode)
            if (($mode -eq '--simulate' -and $enabled.result.enabled -ne $true) -or
                ($mode -eq '--dry-run' -and ($enabled.result.hardware_access -ne $false -or
                 $configured.result.hardware_access -ne $false))) {
                throw 'Current Slow Rise preview/setting failed.'
            }
        }
        $manifest = Invoke-PreflightCli @('manifest')
        foreach ($command in $commands) {
            if ($manifest.commands.$command.kind -cne 'async_job') { throw 'Manifest command missing.' }
            $arguments = @(if ($command -eq 'set-cr-led') { $led } else { $command })
            $refused = Invoke-PreflightCli ($arguments + @('--validation-allow-pending-live-support',
                '--resource','TCPIP0::unsupported.invalid::INSTR')) 2
            if ($refused.error.code -cne 'invalid_resource') { throw 'LIVE refusal failed.' }
        }
        Write-Host 'PASS: CR-LED and Current Slow Rise preflight'
        exit 0
    }
    if ($TraceOnly) {
        $scope = @('--hardware-validation','trace')
        foreach ($mode in @('--dry-run','--simulate')) {
            foreach ($source in @('VOLT','CURR','TWO')) {
                $arguments = @('trace-configure','--source',$source,
                               '--points','10','--interval-s','1') + $mode
                $configured = Invoke-PreflightCli $arguments
                if ($configured.result.source -cne $source -or
                    $configured.result.sample_count -ne $(if ($source -eq 'TWO') {5} else {10})) {
                    throw 'TRACE preview/configuration failed.'
                }
            }
        }
        $plan = Invoke-PreflightCli (@('trace-start','--dry-run') + $scope)
        if ($plan.result.hardware_access -ne $false -or
            $plan.result.validation_only -ne $true) {
            throw 'TRACE contributor dry-run failed.'
        }
        $started = Invoke-PreflightCli @('trace-start','--simulate')
        if ($started.result.source -cne 'TWO' -or $started.result.samples.Count -ne 2) {
            throw 'TRACE simulation failed.'
        }
        $invalid = Invoke-PreflightCli @('trace-configure','--source','TWO',
                          '--points','3','--interval-s','1','--dry-run') 2
        if ($invalid.error.code -cne 'argument_error') {
            throw 'TRACE invalid points were not refused.'
        }
        $fictional = 'TCPIP0::unsupported.invalid::INSTR'
        foreach ($command in @('trace-start','trace-configure')) {
            $required = $(if ($command -eq 'trace-configure') {
                @('--source','TWO','--points','10','--interval-s','1')
            } else { @() })
            foreach ($withOverride in @($false, $true)) {
                $override = @()
                if ($withOverride) { $override = @('--validation-allow-pending-live-support') }
                $refused = Invoke-PreflightCli (@($command) + $required + $override +
                    @('--resource',$fictional)) 2
                if ($refused.error.code -cne 'invalid_resource') {
                    throw 'Unsupported TRACE transport must be refused.'
                }
            }
        }
        Write-Host 'PASS: TRACE-only offline preflight; no VISA opened.'
        exit 0
    }
    if (-not ($TransientOnly -or $FixedAutoOnly -or $FixedSlewVonShortOnly -or $BaseOnly)) {
        foreach ($mode in @('--simulate', '--dry-run')) {
            foreach ($seconds in @('1', '60000')) {
                $result = Invoke-PreflightCli @('set-input-timer', '--seconds', $seconds, $mode)
                if ($result.result.seconds -ne [int]$seconds) { throw 'Timer seconds mismatch.' }
            }
            foreach ($command in @('input-timer-enable', 'input-timer-disable', 'input-timer-status')) {
                $result = Invoke-PreflightCli @($command, $mode)
                if ($mode -eq '--dry-run' -and $result.result.hardware_access -ne $false) {
                    throw 'Timer dry-run accessed hardware.'
                }
            }
        }
        foreach ($seconds in @('0', '60001', '1.5', 'true', 'NaN')) {
            $result = Invoke-PreflightCli @('set-input-timer', '--seconds', $seconds, '--simulate') 2
            if ($result.ok -ne $false) { throw 'Invalid Timer accepted.' }
        }
        $manifest = Invoke-PreflightCli @('manifest')
        foreach ($command in @('set-input-timer', 'input-timer-enable', 'input-timer-disable', 'input-timer-status')) {
            if ($manifest.commands.$command.kind -cne 'async_job') { throw 'Timer Manifest missing.' }
            $setting = @($command)
            if ($command -eq 'set-input-timer') { $setting += @('--seconds', '5') }
            $refusal = Invoke-PreflightCli ($setting + @('--validation-allow-pending-live-support',
                '--resource', 'TCPIP0::unsupported.invalid::INSTR')) 2
            if ($refusal.error.code -cne 'invalid_resource') { throw 'Timer LIVE refusal failed.' }
        }
        Write-Host 'PASS: Input Timer preflight'
        if ($InputTimerOnly) { exit 0 }
    }
    if (-not ($TransientOnly -or $FixedAutoOnly)) {
        $rise = '0.100000000000000000001'
        $threshold = '10.000000000000000000001'
        $slewArgs = @('set-cc', '--current', '1', '--range', 'auto',
                      '--rise-slew', $rise, '--fall-slew', '0.2')
        $vonArgs = @('set-von', '--voltage', $threshold, '--latch', 'off')
        foreach ($mode in @('--simulate', '--dry-run')) {
            $cc = Invoke-PreflightCli ($slewArgs + $mode)
            $von = Invoke-PreflightCli ($vonArgs + $mode)
            if ($cc.result.range -cne 'low' -or $cc.result.rise_slew_a_per_us -cne $rise -or
                $cc.result.fall_slew_a_per_us -cne '0.2' -or $von.result.threshold_v -cne $threshold -or
                $von.result.latch -cne 'off') {
                throw "Fixed CC Slew or VON settings failed in $mode."
            }
            if ($mode -eq '--simulate' -and $cc.result.input_state -cne 'OFF') {
                throw 'Fixed CC Slew setup must leave Input OFF.'
            }
            if ($mode -eq '--dry-run' -and ($cc.result.hardware_access -ne $false -or
                $von.result.hardware_access -ne $false)) {
                throw 'Fixed CC Slew and VON dry-run must report no hardware access.'
            }
        }

        $partialSlew = Invoke-PreflightCli @('set-cc', '--dry-run', '--current', '1',
                                           '--range', 'auto', '--rise-slew', $rise) 2
        $invalidSlew = Invoke-PreflightCli @('set-cc', '--dry-run', '--current', '1',
                                           '--range', 'auto', '--rise-slew', '0.26', '--fall-slew', '0.2') 2
        $partialVon = Invoke-PreflightCli @('set-von', '--dry-run', '--voltage', $threshold) 2
        $shortOn = Invoke-PreflightCli @('short-on', '--simulate') 2
        if ($partialSlew.error.code -cne 'argument_error' -or
            $invalidSlew.error.code -cne 'slew_out_of_range' -or
            $partialVon.error.code -cne 'argument_error' -or $shortOn.error.code -cne 'input_not_on') {
            throw 'Fixed CC Slew, VON or Short argument/state refusal failed.'
        }

        $von = Invoke-PreflightCli @('von-status', '--simulate')
        $short = Invoke-PreflightCli @('short-status', '--simulate')
        $shortOff = Invoke-PreflightCli @('short-off', '--simulate')
        $shortPlan = Invoke-PreflightCli @('short-on', '--dry-run')
        if ($von.result.threshold_v -cne '0' -or $von.result.latch -cne 'on' -or
            $short.result.short_state -cne 'OFF' -or $shortOff.result.short_state -cne 'OFF' -or
            $shortPlan.result.hardware_access -ne $false) {
            throw 'Standalone VON or Short check failed.'
        }

        $manifest = Invoke-PreflightCli @('manifest')
        if ($manifest.schema_version -ne 2 -or $manifest.worker_protocol.schema_versions[0] -ne 3) {
            throw 'Fixed CC Slew, VON and Short must retain Manifest 2 and Worker protocol 3.'
        }
        $commands = @('set-von', 'von-status', 'short-on', 'short-off', 'short-status')
        foreach ($command in $commands) {
            if ($manifest.commands.$command.kind -cne 'async_job') {
                throw "Manifest entry missing: $command."
            }
        }

        # The fictional resource exercises refusal only.
        foreach ($command in (@('set-cc') + $commands)) {
            $setting = switch ($command) {
                'set-cc' { $slewArgs }
                'set-von' { $vonArgs }
                default { $command }
            }
            $refusal = Invoke-PreflightCli (@($setting) + @('--validation-allow-pending-live-support',
                '--resource', 'TCPIP0::unsupported.invalid::INSTR')) 2
            if ($refusal.error.code -cne 'invalid_resource') {
                throw "$command LIVE refusal failed."
            }
        }
        Write-Host 'PASS: Fixed CC Slew, VON and Short preflight'
        if ($FixedSlewVonShortOnly) { exit 0 }
    }
    if (-not $TransientOnly) {
        $fixedCases = @(
            @{ Command = 'set-cc'; Field = 'current'; Low = '2.5'; High = '10' }
            @{ Command = 'set-cv'; Field = 'voltage'; Low = '12'; High = '24' }
            @{ Command = 'set-cr'; Field = 'resistance'; Low = '10'; High = '100' }
        )
        foreach ($case in $fixedCases) {
            $command = $case.Command
            foreach ($mode in @('simulate', 'dry-run')) {
                foreach ($range in @('low', 'high')) {
                    $value = $case[$range]
                    $setting = @(('--' + $case.Field), $value)
                    $output = & $cli $command "--$mode" @setting --range auto --json
                    $code = $LASTEXITCODE
                    $result = ($output -join "`n") | ConvertFrom-Json
                    if ($code -ne 0 -or $result.ok -ne $true -or $result.result.range -cne $range) {
                        throw "$command Auto $range $mode failed."
                    }
                    if ($mode -eq 'simulate' -and $result.result.input_state -cne 'OFF') {
                        throw "$command Auto must leave Input OFF."
                    }
                    if ($mode -eq 'dry-run' -and $result.result.hardware_access -ne $false) {
                        throw "$command Auto dry-run must not access hardware."
                    }
                    Write-Host "PASS: $command Auto $range $mode"
                }
            }
            $setting = @(('--' + $case.Field), $case.Low)
            $output = & $cli $command --dry-run @setting --range high --json
            $code = $LASTEXITCODE
            $result = ($output -join "`n") | ConvertFrom-Json
            if ($code -ne 0 -or $result.result.range -cne 'high') {
                throw "$command explicit High must stay High."
            }
            $output = & $cli $command --dry-run @setting --json
            $code = $LASTEXITCODE
            $result = ($output -join "`n") | ConvertFrom-Json
            if ($code -ne 2 -or $result.error.code -cne 'argument_error') {
                throw "$command Range must remain required."
            }
        }
        $fixedRefusals = @(
            @{ Command = 'set-cc'; Field = 'current'; Value = '6.0001' }
            @{ Command = 'set-cc'; Field = 'current'; Value = '1.0000000000000000001' }
            @{ Command = 'set-cv'; Field = 'voltage'; Value = '18.001' }
            @{ Command = 'set-cv'; Field = 'voltage'; Value = '12.000000000000000001' }
            @{ Command = 'set-cr'; Field = 'resistance'; Value = '0.049999999999999999' }
            @{ Command = 'set-cr'; Field = 'resistance'; Value = '7500.000000000000001' }
        )
        foreach ($case in $fixedRefusals) {
            $setting = @(('--' + $case.Field), $case.Value)
            $output = & $cli $case.Command --dry-run @setting --range auto --json
            $code = $LASTEXITCODE
            $result = ($output -join "`n") | ConvertFrom-Json
            if ($code -ne 2 -or $result.ok -ne $false -or
                $result.error.code -cne 'no_matching_range' -or
                -not $result.error.details.ranges.low -or -not $result.error.details.ranges.high) {
                throw "$($case.Command) Auto must reject the original value $($case.Value)."
            }
            Write-Host "PASS: $($case.Command) Auto exact-value refusal"
        }
        # Fictional resource only: Auto must not bypass Product LIVE refusal.
        foreach ($case in @($fixedCases | Where-Object { $_.Command -ne 'set-cc' })) {
            foreach ($override in @($false, $true)) {
                $extraArgs = @()
                if ($override) { $extraArgs += '--validation-allow-pending-live-support' }
                $setting = @(('--' + $case.Field), $case.Low)
                $output = & $cli $case.Command @setting --range auto @extraArgs `
                    --resource 'TCPIP0::unsupported.invalid::INSTR' --json
                $code = $LASTEXITCODE
                $result = ($output -join "`n") | ConvertFrom-Json
                if ($code -ne 2 -or $result.error.code -cne 'invalid_resource') {
                    throw "$($case.Command) Auto LIVE refusal failed."
                }
            }
        }
        $manifest = ((& $cli manifest --json) -join "`n") | ConvertFrom-Json
        if ($LASTEXITCODE -ne 0 -or $manifest.schema_version -ne 2 -or
            $manifest.worker_protocol.schema_versions[0] -ne 3) {
            throw 'Fixed Auto must retain Manifest 2 and Worker protocol 3.'
        }
        foreach ($case in $fixedCases) {
            $entry = $manifest.commands.($case.Command)
            if ($entry.kind -cne 'async_job' -or ($entry.range_options -join ',') -cne 'auto,low,high') {
                throw "$($case.Command) Manifest Range options failed."
            }
        }
        Write-Host 'PASS: Fixed Auto required Range, manual High, LIVE refusal and Manifest'
        if ($FixedAutoOnly) { exit 0 }
    }
    if (-not $TransientOnly) {
    foreach ($command in @('identify', 'input-state', 'measure')) {
        foreach ($mode in @('simulate', 'dry-run')) {
            $output = & $cli $command "--$mode" --json
            $code = $LASTEXITCODE
            $result = ($output -join "`n") | ConvertFrom-Json
            if ($code -ne 0 -or $result.ok -ne $true -or $result.mode -ne $mode) {
                throw "$command $mode failed."
            }
            Write-Host "PASS: $command $mode JSON"
        }
    }
    $output = & $cli measure --json
    $code = $LASTEXITCODE
    $result = ($output -join "`n") | ConvertFrom-Json
    if ($code -ne 2 -or $result.ok -ne $false -or $result.error.code -ne 'missing_resource') {
        throw 'Missing-resource refusal failed.'
    }
    Write-Host 'PASS: LIVE requires an explicit resource'
    $output = & $cli identify --dry-run --backend '@py' --json
    $code = $LASTEXITCODE
    $result = ($output -join "`n") | ConvertFrom-Json
    if ($code -ne 2 -or $result.ok -ne $false -or $result.error.code -ne 'unsupported_backend') {
        throw 'Backend refusal failed.'
    }
    Write-Host 'PASS: backend restriction'
    foreach ($mode in @('simulate','dry-run')) {
        $output = & $cli set-cc "--$mode" --current 1.5 --range low --json
        $result = ($output -join "`n") | ConvertFrom-Json
        if ($LASTEXITCODE -ne 0 -or $result.ok -ne $true) { throw "set-cc $mode failed." }
        Write-Host "PASS: set-cc $mode"
        $output = & $cli set-cv "--$mode" --voltage 5 --range low --json
        $result = ($output -join "`n") | ConvertFrom-Json
        if ($LASTEXITCODE -ne 0 -or $result.ok -ne $true) { throw "set-cv $mode failed." }
        Write-Host "PASS: set-cv $mode"
        $output = & $cli input-off "--$mode" --json
        $result = ($output -join "`n") | ConvertFrom-Json
        if ($LASTEXITCODE -ne 0 -or $result.ok -ne $true) { throw "input-off $mode failed." }
        Write-Host "PASS: input-off $mode"
    }
    foreach ($range in @('low', 'high')) {
        $resistance = if ($range -eq 'low') { '1.23456789' } else { '123.456789' }
        foreach ($mode in @('simulate', 'dry-run')) {
            $output = & $cli set-cr "--$mode" --resistance $resistance --range $range --json
            $code = $LASTEXITCODE
            $result = ($output -join "`n") | ConvertFrom-Json
            $expected = [double]::Parse($resistance, [Globalization.CultureInfo]::InvariantCulture)
            if ($code -ne 0 -or $result.ok -ne $true -or $result.mode -ne $mode -or
                $result.result.range -ne $range -or $result.result.resistance_ohm -ne $expected) {
                throw "set-cr $range $mode readback failed."
            }
            if ($mode -eq 'simulate' -and $result.result.input_state -ne 'OFF') {
                throw 'CR configuration must leave simulated Input OFF.'
            }
            if ($mode -eq 'dry-run' -and $result.result.hardware_access -ne $false) {
                throw 'CR dry-run must not access hardware.'
            }
            Write-Host "PASS: set-cr $range $mode"
        }
    }
    $output = & $cli set-cr --dry-run --resistance 10.0001 --range low --json
    $code = $LASTEXITCODE
    $result = ($output -join "`n") | ConvertFrom-Json
    if ($code -ne 2 -or $result.error.code -ne 'resistance_out_of_range') {
        throw 'CR range refusal failed.'
    }
    $output = & $cli set-cr --dry-run --resistance 5 --json
    $code = $LASTEXITCODE
    $result = ($output -join "`n") | ConvertFrom-Json
    if ($code -ne 2 -or $result.error.code -ne 'argument_error') {
        throw 'CR explicit range requirement failed.'
    }
    # Fictional resource only: Core must reject CR before any VISA session opens.
    foreach ($override in @($false, $true)) {
        $extraArgs = @()
        if ($override) { $extraArgs += '--validation-allow-pending-live-support' }
        $output = & $cli set-cr --resource 'TCPIP0::unsupported.invalid::INSTR' `
            --resistance 5 --range low @extraArgs --json
        $code = $LASTEXITCODE
        $result = ($output -join "`n") | ConvertFrom-Json
        if ($code -ne 2 -or $result.error.code -ne 'invalid_resource') {
            throw 'CR LIVE refusal failed.'
        }
    }
    Write-Host 'PASS: CR argument and LIVE refusal'
    foreach ($power in @('0', '12.34', '250')) {
        foreach ($mode in @('simulate', 'dry-run')) {
            $output = & $cli set-cw "--$mode" --power $power --json
            $code = $LASTEXITCODE
            $result = ($output -join "`n") | ConvertFrom-Json
            $expected = [double]::Parse($power, [Globalization.CultureInfo]::InvariantCulture)
            if ($code -ne 0 -or $result.ok -ne $true -or $result.command -ne 'set-cw' -or
                $result.mode -ne $mode -or $result.result.power_w -ne $expected -or
                $result.result.PSObject.Properties.Name -contains 'range') {
                throw "set-cw $power W $mode readback failed."
            }
            if ($mode -eq 'simulate' -and ($result.result.input_state -ne 'OFF' -or
                $result.result.function_mode -ne 'FIX' -or $result.result.function -ne 'POW')) {
                throw 'CW configuration must confirm Fixed CW and leave simulated Input OFF.'
            }
            if ($mode -eq 'dry-run' -and $result.result.hardware_access -ne $false) {
                throw 'CW dry-run must not access hardware.'
            }
            Write-Host "PASS: set-cw $power W $mode"
        }
    }
    $cwRefusals = @(
        @{ Arguments = @(); Code = 'argument_error'; Name = 'required power' }
        @{ Arguments = @('--power', '5', '--range', 'low'); Code = 'argument_error'; Name = 'no range' }
        @{ Arguments = @('--power', '-0.01'); Code = 'power_out_of_range'; Name = 'negative power' }
        @{ Arguments = @('--power', '250.01'); Code = 'power_out_of_range'; Name = 'maximum power' }
        @{ Arguments = @('--power', '250.000000000000000001'); Code = 'power_out_of_range'; Name = 'exact upper bound' }
        @{ Arguments = @('--power', '12.345'); Code = 'invalid_power_resolution'; Name = 'power step' }
        @{ Arguments = @('--power', '12.340000000000000001'); Code = 'invalid_power_resolution'; Name = 'no rounding' }
        @{ Arguments = @('--power', 'NaN'); Code = 'invalid_power'; Name = 'nonfinite power' }
        @{ Arguments = @('--power', 'Infinity'); Code = 'invalid_power'; Name = 'infinite power' }
        @{ Arguments = @('--power', 'text'); Code = 'invalid_power'; Name = 'nonnumeric power' }
    )
    foreach ($case in $cwRefusals) {
        $cwArgs = $case.Arguments
        $output = & $cli set-cw --dry-run @cwArgs --json
        $code = $LASTEXITCODE
        $result = ($output -join "`n") | ConvertFrom-Json
        if ($code -ne 2 -or $result.ok -ne $false -or $result.command -ne 'set-cw' -or
            $result.error.code -ne $case.Code) {
            throw "CW $($case.Name) refusal failed."
        }
        Write-Host "PASS: CW $($case.Name) refusal"
    }
    # Fictional resource only: CW must fail before VISA opens, even with the override.
    foreach ($override in @($false, $true)) {
        $extraArgs = @()
        if ($override) { $extraArgs += '--validation-allow-pending-live-support' }
        $output = & $cli set-cw --resource 'TCPIP0::unsupported.invalid::INSTR' `
            --power 5 @extraArgs --json
        $code = $LASTEXITCODE
        $result = ($output -join "`n") | ConvertFrom-Json
        if ($code -ne 2 -or $result.ok -ne $false -or $result.command -ne 'set-cw' -or
            $result.error.code -ne 'invalid_resource') {
            throw 'CW LIVE refusal failed.'
        }
        Write-Host "PASS: CW LIVE refusal (override: $override)"
    }
    $output = & $cli input-on --simulate --confirm --json
    $result = ($output -join "`n") | ConvertFrom-Json
    if ($LASTEXITCODE -ne 0 -or $result.result.input_state -ne 'ON') {
        throw 'Simulated explicit Input ON failed.'
    }
    $output = & $cli input-on --simulate --json
    $result = ($output -join "`n") | ConvertFrom-Json
    if ($LASTEXITCODE -ne 2 -or $result.error.code -ne 'confirmation_required') {
        throw 'Input ON confirmation refusal failed.'
    }
    }
    # Transient-only selection keeps local verification scoped to this feature.
    $transientBase = @('--range', 'auto', '--level-a', '1', '--level-b', '2',
        '--rise-slew', '0.1', '--fall-slew', '0.1')
    foreach ($transientMode in @('continuous', 'pulse', 'toggle')) {
        $widths = switch ($transientMode) {
            'continuous' { @('--width-a', '0.00002', '--width-b', '3600') }
            'pulse' { @('--pulse-width', '0.001') }
            'toggle' { @() }
        }
        foreach ($mode in @('simulate', 'dry-run')) {
            $output = & $cli set-transient-cc "--$mode" --transient-mode $transientMode @transientBase @widths --json
            $code = $LASTEXITCODE
            $result = ($output -join "`n") | ConvertFrom-Json
            if ($code -ne 0 -or $result.ok -ne $true -or $result.result.range -ne 'low') {
                throw "Transient $transientMode $mode setup failed."
            }
            if ($mode -eq 'simulate' -and ($result.result.enabled -ne $false -or
                $result.result.configured -ne $true -or $result.result.mode -ne $transientMode)) {
                throw 'Transient simulated setup state failed.'
            }
            if ($mode -eq 'dry-run' -and $result.result.hardware_access -ne $false) {
                throw 'Transient dry-run must not access hardware.'
            }
            Write-Host "PASS: Transient $transientMode $mode"
        }
    }
    $output = & $cli set-transient-cc --simulate --transient-mode toggle @transientBase `
        --rise-slew '0.3000000000000000001' --json
    $code = $LASTEXITCODE
    $result = ($output -join "`n") | ConvertFrom-Json
    if ($code -ne 0 -or $result.result.range -ne 'high' -or
        $result.result.configuration.rise_slew_a_per_us -cne '0.3000000000000000001') {
        throw 'Transient Auto High fallback or exact slew reporting failed.'
    }
    Write-Host 'PASS: Transient Auto High fallback and exact slew reporting'
    $transientRefusals = @(
        @{ Arguments = @('--level-a', '1.000000000000000001'); Code = 'no_matching_range' }
        @{ Arguments = @('--range', 'low', '--fall-slew', '0.251'); Code = 'slew_out_of_range' }
        @{ Arguments = @('--level-b', '61'); Code = 'no_matching_range' }
        @{ Arguments = @('--rise-slew', 'NaN'); Code = 'invalid_transient_value' }
        @{ Arguments = @('--width-a', '0.001'); Code = 'argument_error' }
        @{ Arguments = @('--transient-mode', 'pulse'); Code = 'argument_error' }
        @{ Arguments = @('--transient-mode', 'pulse', '--pulse-width', '0.0000205'); Code = 'invalid_width_resolution' }
    )
    foreach ($case in $transientRefusals) {
        $caseArgs = $case.Arguments
        $output = & $cli set-transient-cc --dry-run --transient-mode toggle @transientBase @caseArgs --json
        $code = $LASTEXITCODE
        $result = ($output -join "`n") | ConvertFrom-Json
        if ($code -ne 2 -or $result.ok -ne $false -or $result.error.code -ne $case.Code) {
            throw "Transient argument refusal failed: $($case.Code)."
        }
        Write-Host "PASS: Transient argument refusal $($case.Code)"
    }
    $newTransientCases = @(
        @{Command='set-transient-cv';Function='CV';A='1';B='2';HighA='24';HighB='25'},
        @{Command='set-transient-cr';Function='CR';A='1';B='2';HighA='10';HighB='1000'},
        @{Command='set-transient-cw';Function='CW';A='0';B='250'}
    )
    foreach ($case in $newTransientCases) {
        foreach ($waveform in @('continuous', 'pulse', 'toggle')) {
            $setup = @('--transient-mode', $waveform, '--level-a', $case.A, '--level-b', $case.B)
            $expectedRange = 'low'
            if ($case.Function -eq 'CW') { $expectedRange = $null }
            else {
                $selection = $(if ($waveform -eq 'pulse') { 'low' } elseif ($waveform -eq 'toggle') { 'high' } else { 'auto' })
                $setup += @('--range', $selection)
                if ($selection -eq 'high') {
                    $setup += @('--level-a', $case.HighA, '--level-b', $case.HighB)
                    $expectedRange = 'high'
                }
            }
            if ($waveform -eq 'continuous') { $setup += @('--width-a', '0.0000205', '--width-b', '3600') }
            if ($waveform -eq 'pulse') { $setup += @('--pulse-width', '0.001000000000000000001') }
            foreach ($mode in @('simulate', 'dry-run')) {
                $output = & $cli $case.Command "--$mode" @setup --json
                $code = $LASTEXITCODE
                $result = ($output -join "`n") | ConvertFrom-Json
                if ($code -ne 0 -or $result.ok -ne $true -or
                    $result.result.range -cne $expectedRange -or $result.result.function -cne $case.Function) {
                    throw "$($case.Command) $waveform $mode failed."
                }
                if ($mode -eq 'simulate' -and ($result.result.enabled -ne $false -or
                    $result.result.mode -cne $waveform)) { throw 'Invalid Transient setup state.' }
                if ($mode -eq 'dry-run' -and $result.result.hardware_access -ne $false) {
                    throw 'Transient dry-run must not access hardware.'
                }
                Write-Host "PASS: $($case.Command) $waveform $mode"
            }
        }
        $setup = @('--transient-mode', 'toggle', '--level-a', $case.A, '--level-b', $case.B)
        if ($case.Function -ne 'CW') { $setup += @('--range', 'auto') }
        $refusals = @(
            @{Args=@('--rise-slew', '0.1');Code='argument_error'},
            @{Args=@('--level-a', 'NaN');Code='invalid_transient_value'},
            @{Args=@('--width-a', '0.001');Code='argument_error'},
            @{Args=@('--transient-mode', 'pulse', '--pulse-width', '0.000019');Code='width_out_of_range'}
        )
        if ($case.Function -eq 'CV') { $refusals += @{Args=@('--level-a','18.001');Code='no_matching_range'} }
        if ($case.Function -eq 'CR') { $refusals += @{Args=@('--level-a','5','--level-b','100');Code='no_matching_range'} }
        if ($case.Function -eq 'CW') {
            $refusals += @{Args=@('--range','auto');Code='argument_error'}
            $refusals += @{Args=@('--level-a','1.000000000000000001');Code='invalid_power_resolution'}
        }
        foreach ($refusal in $refusals) {
            $extras = $refusal.Args
            $output = & $cli $case.Command --dry-run @setup @extras --json
            $code = $LASTEXITCODE
            $result = ($output -join "`n") | ConvertFrom-Json
            if ($code -ne 2 -or $result.error.code -cne $refusal.Code) {
                throw "$($case.Command) refusal failed: $($refusal.Code)."
            }
        }
        foreach ($override in @($false, $true)) {
            $extras = @()
            if ($override) { $extras += '--validation-allow-pending-live-support' }
            $output = & $cli $case.Command @setup @extras --resource 'TCPIP0::unsupported.invalid::INSTR' --json
            $code = $LASTEXITCODE
            $result = ($output -join "`n") | ConvertFrom-Json
            if ($code -ne 2 -or $result.error.code -cne 'invalid_resource') {
                throw "$($case.Command) LIVE refusal failed."
            }
        }
    }
    $transientCommands = @('set-transient-cc', 'transient-enable', 'transient-trigger',
        'transient-disable', 'transient-status')
    foreach ($command in $transientCommands) {
        $setup = @()
        if ($command -eq 'set-transient-cc') { $setup = @('--transient-mode', 'toggle') + $transientBase }
        foreach ($override in @($false, $true)) {
            $extraArgs = @()
            if ($override) { $extraArgs += '--validation-allow-pending-live-support' }
            $output = & $cli $command @setup --resource 'TCPIP0::unsupported.invalid::INSTR' @extraArgs --json
            $code = $LASTEXITCODE
            $result = ($output -join "`n") | ConvertFrom-Json
            if ($code -ne 2 -or $result.error.code -ne 'invalid_resource') {
                throw "Transient LIVE refusal failed: $command."
            }
            Write-Host "PASS: $command LIVE refusal (override: $override)"
        }
    }
    foreach ($command in @('transient-enable', 'transient-trigger', 'transient-disable', 'transient-status')) {
        $output = & $cli $command --dry-run --json
        $code = $LASTEXITCODE
        $result = ($output -join "`n") | ConvertFrom-Json
        if ($code -ne 0 -or $result.result.hardware_access -ne $false) {
            throw "Transient control dry-run failed: $command."
        }
        Write-Host "PASS: $command dry-run"
    }
    $output = & $cli transient-status --simulate --json
    $code = $LASTEXITCODE
    $result = ($output -join "`n") | ConvertFrom-Json
    if ($code -ne 0 -or $result.result.configured -ne $false -or $result.result.enabled -ne $false) {
        throw 'Standalone Transient simulation must start unconfigured.'
    }
    Write-Host 'PASS: standalone Transient status'
    $manifest = ((& $cli manifest --json) -join "`n") | ConvertFrom-Json
    if ($LASTEXITCODE -ne 0 -or $manifest.schema_version -ne 2 -or
        $manifest.worker_protocol.schema_versions[0] -ne 3 -or
        $manifest.commands.'set-cr'.kind -ne 'async_job' -or
        $manifest.commands.'set-cw'.kind -ne 'async_job') {
        throw 'Worker manifest check failed.'
    }
    foreach ($command in ($transientCommands + @('set-transient-cv', 'set-transient-cr', 'set-transient-cw'))) {
        if ($manifest.commands.$command.kind -ne 'async_job') {
            throw "Transient Manifest entry missing: $command."
        }
    }
    Write-Host 'PASS: offline control commands and Worker manifest'
    exit 0
} catch {
    Write-Host "FAIL: $($_.Exception.Message)"
    exit 3
}

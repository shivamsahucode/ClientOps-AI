package clientops
import rego.v1
default allow := false

permissions := {
    "manage_team": {"admin"},
    "invite": {"admin"},
    "read_audit": {"admin","auditor"},
    "read": {"admin","support","investigator","reviewer","approver","auditor"},
    "create": {"admin","support","investigator"},
    "investigate": {"admin","investigator"},
    "cancel": {"admin","investigator"}
}
allow if {
    same_tenant
    remediation_scope
    input.kind == "user"
    input.action == "remediate"
    some role in input.roles
    role in {"admin","investigator"}
}

remediation_scope if { input.tenant == "north" }
remediation_scope if { regex.match("^org_[0-9a-f]{32}$",input.tenant) }

review_roles := {
    "triage": {"admin","investigator"},
    "manage_catalog": {"admin"},
    "manage_integrations": {"admin"},
    "review_patch": {"reviewer","approver","auditor","admin"},
    "decide_patch": {"reviewer","approver"},
    "publish_draft": {"approver"}
}
allow if {
    same_tenant
    remediation_scope
    input.kind == "user"
    some role in input.roles
    role in review_roles[input.action]
}

valid_scenario if { input.scenario in {"release","dependency","thin"} }
valid_scenario if { regex.match("^live:[0-9a-f]{32}$", input.scenario) }

tools := {"diagnostics":"obs","changes":"deploy","critic":"review","communication":"draft"}

same_tenant if {
    regex.match("^org_[0-9a-f]{32}$",input.tenant)
    input.tenant == input.resource_tenant
}

same_tenant if {
    input.tenant in {"north","south"}
    input.tenant == input.resource_tenant
}

allow if {
    same_tenant
    input.kind == "user"
    some role in input.roles
    role in permissions[input.action]
    context_allowed
}
context_allowed if { input.action != "cancel" }
context_allowed if { "admin" in input.roles }
context_allowed if { input.subject == input.owner }

allow if {
    same_tenant
    input.kind == "agent"
    input.action == "execute"
    input.status == "running"
    input.tool == tools[input.agent]
    input.scenario == input.resource_scenario
    valid_scenario
    some role in input.roles
    role in permissions["investigate"]
}

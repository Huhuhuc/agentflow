"""Versioned additive schema upgrades. Future column changes require a new migration."""
from sqlalchemy import Column, MetaData, String, Table, inspect, select
from .database import Base, engine
from . import models  # register metadata

VERSIONS = [
    # Index metadata is additive; existing policy and run snapshots remain unchanged.
    ("001_core", ("tenants","users","workflows","workflow_versions","executions","execution_logs","templates","agent_feedbacks","workflow_run_snapshots","agent_runs","agent_tickets","business_leases")),
    ("002_service", ("service_catalogues","service_orders","service_policies","service_conversations","service_tasks","service_turns","service_audits","service_ticket_states","business_dispatches","service_datasets","service_experiments")),
    ("003_policy_indexes", ("policy_indexes",)),
    ("004_tenant_retrieval_settings", ()),
    ("005_feedback_library", ("feedback_libraries", "feedback_documents")),
]
version_table = Table("schema_versions", MetaData(), Column("version",String(40),primary_key=True))


def upgrade(target_engine):
    with target_engine.begin() as connection:
        version_table.create(connection,checkfirst=True)
        applied=set(connection.scalars(select(version_table.c.version)))
        known={version for version,_ in VERSIONS}
        if applied-known:raise RuntimeError("Database schema is newer than this application")
        for version,names in VERSIONS:
            if version in applied:continue
            if version == "004_tenant_retrieval_settings":
                columns = {c["name"] for c in inspect(connection).get_columns("service_catalogues")}
                if "retrieval_mode" not in columns:
                    connection.exec_driver_sql("ALTER TABLE service_catalogues ADD COLUMN retrieval_mode VARCHAR(20) NOT NULL DEFAULT 'lexical'")
                if "retrieval_abstention_threshold" not in columns:
                    connection.exec_driver_sql("ALTER TABLE service_catalogues ADD COLUMN retrieval_abstention_threshold FLOAT")
                connection.exec_driver_sql("UPDATE service_catalogues SET retrieval_mode = 'lexical' WHERE retrieval_mode IS NULL")
                connection.execute(version_table.insert().values(version=version))
                continue
            existing=set(inspect(connection).get_table_names())
            for name in names:
                table=Base.metadata.tables[name]
                if name in existing:
                    columns={c["name"] for c in inspect(connection).get_columns(name)}
                    if set(table.columns.keys())-columns:
                        raise RuntimeError("Existing table "+name+" needs a column migration; automatic stamping refused")
                table.create(connection,checkfirst=True)
            connection.execute(version_table.insert().values(version=version))


if __name__=="__main__":
    upgrade(engine)
    print("Schema upgraded to 005_feedback_library; existing rows preserved.")

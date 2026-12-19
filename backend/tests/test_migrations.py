from sqlalchemy import create_engine,inspect,select
from app.migrations import upgrade,version_table


def test_fresh_and_repeated_upgrade_preserves_rows(tmp_path):
    engine=create_engine("sqlite:///"+str(tmp_path/"upgrade.db"))
    upgrade(engine)
    with engine.begin() as connection:
        connection.exec_driver_sql("INSERT INTO tenants(id,name,plan,created_at) VALUES ('kept','Existing tenant','pro',CURRENT_TIMESTAMP)")
    upgrade(engine)
    with engine.connect() as connection:
        assert connection.exec_driver_sql("SELECT name FROM tenants WHERE id='kept'").scalar()=="Existing tenant"
        assert set(connection.scalars(select(version_table.c.version)))=={"001_core","002_service","003_policy_indexes","004_tenant_retrieval_settings","005_feedback_library"}
        assert "service_tasks" in inspect(connection).get_table_names()
        assert {"retrieval_mode", "retrieval_abstention_threshold"} <= {c["name"] for c in inspect(connection).get_columns("service_catalogues")}
    engine.dispose()


def test_legacy_database_additive_upgrade(tmp_path):
    engine=create_engine("sqlite:///"+str(tmp_path/"legacy.db"))
    from app.database import Base
    from app.migrations import VERSIONS
    with engine.begin() as connection:
        for name in VERSIONS[0][1]:Base.metadata.tables[name].create(connection)
        connection.exec_driver_sql("INSERT INTO tenants(id,name,plan,created_at) VALUES ('old','Legacy tenant','pro',CURRENT_TIMESTAMP)")
    upgrade(engine)
    with engine.connect() as connection:
        assert connection.exec_driver_sql("SELECT count(*) FROM tenants").scalar()==1
        assert "service_policies" in inspect(connection).get_table_names()
    engine.dispose()


def test_tenant_retrieval_migration_adds_only_missing_columns(tmp_path):
    engine=create_engine("sqlite:///"+str(tmp_path/"tenant-retrieval.db"))
    upgrade(engine)
    with engine.begin() as connection:
        connection.exec_driver_sql("ALTER TABLE service_catalogues DROP COLUMN retrieval_abstention_threshold")
        connection.exec_driver_sql("ALTER TABLE service_catalogues DROP COLUMN retrieval_mode")
        connection.execute(version_table.delete().where(version_table.c.version=="004_tenant_retrieval_settings"))
    upgrade(engine)
    with engine.connect() as connection:
        columns={c["name"] for c in inspect(connection).get_columns("service_catalogues")}
        assert {"retrieval_mode", "retrieval_abstention_threshold"} <= columns
    engine.dispose()

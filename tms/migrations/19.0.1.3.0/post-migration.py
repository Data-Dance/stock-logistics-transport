# Copyright 2026 Data Dance s.r.o.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).


def migrate(cr, version):
    """The default stages were created with the installing user's company,
    which hides them from every other company now that stages have a company
    record rule. Make the stages shipped by the module shared again."""
    cr.execute(
        """
        UPDATE tms_stage s
           SET company_id = NULL
          FROM ir_model_data d
         WHERE d.model = 'tms.stage'
           AND d.module = 'tms'
           AND d.res_id = s.id
        """
    )

from flask import Flask, render_template, request, redirect, url_for, session, flash
import mysql.connector
import os
from datetime import datetime
from functools import wraps
import secrets


app = Flask(__name__)
app.secret_key = 'una_clave_secreta_segura'



def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not session.get('logged_in'):
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function

@app.route('/login', methods=['GET', 'POST'])
def login():
    error = None
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        if username == 'admin' and password == '12345678':
            session['logged_in'] = True
            flash("¡Login exitoso!", "success")
            return redirect(url_for('index'))
        else:
            error = 'Usuario o contraseña incorrectos'
            flash(error, "error")
    return render_template('login.html', error=error)

@app.route('/logout')
@login_required
def logout():
    session.clear()
    flash("Has cerrado sesión.", "info")
    return redirect(url_for('login'))

# Conexión a la base de datos
def get_db_connection():
    return mysql.connector.connect(
        host='localhost',
        user='root',
        password='12345678',
        database='luxury_spabd'
    )

# Módulo de inicio

@app.route('/')
@login_required
def index():
    return render_template('index.html', session=session)

# Módulo 1: Ingreso de motocicletas

@app.route('/ingreso', methods=['GET', 'POST'])
@login_required
def ingreso():
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    if request.method == 'POST':
        
        placa = request.form['placa']
        marca = request.form['marca']
        modelo = request.form['modelo']
        nombre_cliente = request.form['nombre_cliente']
        telefono_cliente = request.form['telefono_cliente']
        tipo_lavada_id = request.form['tipo_lavada']

        # Verificar si el usuario ya existe
        cursor.execute("SELECT * FROM usuarios WHERE telefono = %s", (telefono_cliente,))
        usuario = cursor.fetchone()

        if usuario:
            # Si el usuario existe, obtener su ID
            usuario_id = usuario['id']
        else:
            # Si el usuario no existe, redirigir a una página de confirmación
            return render_template('confirmar_usuario.html', nombre_cliente=nombre_cliente, telefono_cliente=telefono_cliente, placa=placa, marca=marca, modelo=modelo, tipo_lavada_id=tipo_lavada_id)

        # Insertar motocicleta
        cursor.execute("""
            INSERT INTO motocicletas (placa, marca, modelo, nombre_cliente, telefono_cliente, tipo_lavada_id, usuario_id)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
        """, (placa, marca, modelo, nombre_cliente, telefono_cliente, tipo_lavada_id, usuario_id))

        conn.commit()
        conn.close()

        # ✅ Mensaje de éxito
        flash("Lavada registrada con éxito ✅", "success")

        return redirect(url_for('ingreso'))

    cursor.execute("SELECT * FROM tipos_lavada")
    tipos_lavada = cursor.fetchall()
    conn.close()
    return render_template('ingreso.html', tipos_lavada=tipos_lavada)

# Módulo 2: Lavado en proceso

@app.route('/proceso_lavado')
@login_required
def proceso_lavado():
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("""
        SELECT m.id, m.placa, m.marca, m.modelo, m.nombre_cliente, m.fecha_ingreso, m.estado
        FROM motocicletas m
        WHERE m.estado IN ('en espera', 'en lavado')
        ORDER BY m.fecha_ingreso ASC
    """)
    motos = cursor.fetchall()

    cursor.close()
    conn.close()
    return render_template('proceso_lavado.html', motos=motos)

#cambios de estado 

@app.route('/cambiar_estado/<int:moto_id>/<string:nuevo_estado>', methods=['POST'])
@login_required
def cambiar_estado(moto_id, nuevo_estado):
    conn = get_db_connection()
    cursor = conn.cursor()

    if nuevo_estado == 'en lavado':
        # Cambiar estado a "en lavado"
        cursor.execute("UPDATE motocicletas SET estado = %s WHERE id = %s", (nuevo_estado, moto_id))

        # Obtener el ID del tipo de lavada
        cursor.execute("SELECT tipo_lavada_id FROM motocicletas WHERE id = %s", (moto_id,))
        tipo_lavada = cursor.fetchone()

        if tipo_lavada:
            # Registrar fecha de inicio del lavado
            cursor.execute("""
                INSERT INTO registro_lavadas (motocicleta_id, fecha_inicio, tipo)
                VALUES (%s, %s, %s)
            """, (moto_id, datetime.now(), tipo_lavada[0]))

    elif nuevo_estado == 'lavada':
        # Cambiar estado a "lavada"
        cursor.execute("UPDATE motocicletas SET estado = %s WHERE id = %s", (nuevo_estado, moto_id))

        # Registrar fecha de fin del lavado
        cursor.execute("""
            UPDATE registro_lavadas
            SET fecha_fin = %s
            WHERE motocicleta_id = %s
            ORDER BY id DESC
            LIMIT 1
        """, (datetime.now(), moto_id))

        # Incrementar el total de lavadas del usuario
        cursor.execute("""
            UPDATE usuarios u
            JOIN motocicletas m ON u.id = m.usuario_id
            SET u.total_lavadas = u.total_lavadas + 1
            WHERE m.id = %s
        """, (moto_id,))

        # Si total_lavadas llega a múltiplo de 10 → otorgar lavada gratis
        cursor.execute("""
            UPDATE usuarios
            SET lavadas_gratis = lavadas_gratis + 1
            WHERE id = (
                SELECT usuario_id FROM motocicletas WHERE id = %s
            ) AND (total_lavadas % 10 = 0)
        """, (moto_id,))

    conn.commit()
    cursor.close()
    conn.close()
    return redirect(url_for('proceso_lavado'))


# Módulo 3: Historial de lavadas con paginación
@app.route('/historial')
@login_required
def historial():
    telefono = request.args.get('telefono', '').strip()
    filtro_fecha = request.args.get('filtro_fecha', '').strip()
    fecha_especifica = request.args.get('fecha_especifica', '').strip()
    page = request.args.get('page', 1, type=int)
    per_page = 10

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    base_query = """
        SELECT 
            m.placa,
            m.marca,
            m.nombre_cliente,
            m.telefono_cliente,
            t.nombre AS tipo_lavada,
            m.fecha_ingreso,
            r.fecha_inicio,
            r.fecha_fin
        FROM motocicletas m
        INNER JOIN registro_lavadas r ON m.id = r.motocicleta_id
        INNER JOIN tipos_lavada t ON m.tipo_lavada_id = t.id
        WHERE m.estado = 'lavada'
    """

    filtros = []
    valores = []

    if telefono:
        filtros.append("m.telefono_cliente LIKE %s")
        valores.append(f"%{telefono}%")

    if fecha_especifica:
        filtros.append("DATE(r.fecha_fin) = %s")
        valores.append(fecha_especifica)
    elif filtro_fecha == 'dia':
        filtros.append("DATE(r.fecha_fin) = CURDATE()")
    elif filtro_fecha == 'semana':
        filtros.append("YEARWEEK(r.fecha_fin, 1) = YEARWEEK(CURDATE(), 1)")
    elif filtro_fecha == 'mes':
        filtros.append("YEAR(r.fecha_fin) = YEAR(CURDATE()) AND MONTH(r.fecha_fin) = MONTH(CURDATE())")

    if filtros:
        base_query += " AND " + " AND ".join(filtros)

    count_query = f"SELECT COUNT(*) AS total FROM ({base_query}) AS sub"
    cursor.execute(count_query, valores)
    total_registros = cursor.fetchone()['total']

    base_query += " ORDER BY r.fecha_fin DESC LIMIT %s OFFSET %s"
    valores.extend([per_page, (page - 1) * per_page])
    cursor.execute(base_query, valores)
    historial = cursor.fetchall()

    total_pages = (total_registros + per_page - 1) // per_page

    cursor.close()
    conn.close()
    return render_template(
        'historial.html',
        historial=historial,
        page=page,
        total_pages=total_pages,
        telefono=telefono,
        filtro_fecha=filtro_fecha,
        fecha_especifica=fecha_especifica
    )


# Módulo 4: Gestión de Usuarios
@app.route('/usuarios', methods=['GET', 'POST'])
def usuarios():
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    # Registro de usuario nuevo (POST)
    if request.method == 'POST':
        nombre = request.form['nombre']
        telefono = request.form['telefono']
        cursor.execute("INSERT INTO usuarios (nombre, telefono) VALUES (%s, %s)", (nombre, telefono))
        conn.commit()

    # Filtros y paginación
    telefono = request.args.get('telefono', '')
    pagina = int(request.args.get('pagina', 1))
    por_pagina = 10
    offset = (pagina - 1) * por_pagina

    if telefono:
        cursor.execute("SELECT COUNT(*) AS total FROM usuarios WHERE telefono LIKE %s", (f"%{telefono}%",))
        total_registros = cursor.fetchone()['total']
        cursor.execute("""
            SELECT * FROM usuarios WHERE telefono LIKE %s
            ORDER BY id DESC LIMIT %s OFFSET %s
        """, (f"%{telefono}%", por_pagina, offset))
    else:
        cursor.execute("SELECT COUNT(*) AS total FROM usuarios")
        total_registros = cursor.fetchone()['total']
        cursor.execute("SELECT * FROM usuarios ORDER BY id DESC LIMIT %s OFFSET %s", (por_pagina, offset))

    usuarios = cursor.fetchall()

    # Calcular lavadas por usuario
    for u in usuarios:
        cursor.execute("""
            SELECT COUNT(*) as total
            FROM registro_lavadas r
            JOIN motocicletas m ON r.motocicleta_id = m.id
            WHERE m.usuario_id = %s
        """, (u['id'],))
        result = cursor.fetchone()
        u['total_lavadas'] = result['total'] if result else 0
        u['lavadas_gratis'] = u['total_lavadas'] // 10


    total_paginas = (total_registros + por_pagina - 1) // por_pagina  # redondeo hacia arriba

    return render_template('usuarios.html',
                           usuarios=usuarios,
                           pagina_actual=pagina,
                           total_paginas=total_paginas,
                           telefono=telefono)



#agregar usuario
@login_required
@app.route('/agregar_usuario', methods=['POST'])
def agregar_usuario():
    conn = get_db_connection()
    cursor = conn.cursor()

    nombre = request.form['nombre']
    telefono = request.form['telefono']
    placa = request.form['placa']
    marca = request.form['marca']
    modelo = request.form['modelo']
    tipo_lavada_id = request.form['tipo_lavada_id']

    # Insertar nuevo usuario con total_lavadas inicializado a 0
    cursor.execute("""
        INSERT INTO usuarios (nombre, telefono, total_lavadas)
        VALUES (%s, %s, %s)
    """, (nombre, telefono, 0))  # Inicializar total_lavadas en 0
    conn.commit()

    # Obtener el ID del nuevo usuario
    usuario_id = cursor.lastrowid

    # Insertar motocicleta
    cursor.execute("""
        INSERT INTO motocicletas (placa, marca, modelo, nombre_cliente, telefono_cliente, tipo_lavada_id, usuario_id)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
    """, (placa, marca, modelo, nombre, telefono, tipo_lavada_id, usuario_id))

    conn.commit()
    cursor.close()
    conn.close()
    return redirect(url_for('ingreso'))

from flask import flash, redirect, url_for

@login_required
@app.route('/redimir_lavada/<int:usuario_id>', methods=['POST'])
def redimir_lavada(usuario_id):
    conn = None
    cursor = None
    
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)

        # Verificar si el usuario existe y obtener sus datos
        cursor.execute("SELECT nombre, telefono, total_lavadas FROM usuarios WHERE id = %s", (usuario_id,))
        usuario = cursor.fetchone()

        if not usuario:
            flash('Usuario no encontrado.', 'error')
            return redirect(url_for('usuarios'))

        # Verificar si el usuario tiene al menos 10 lavadas
        if usuario['total_lavadas'] < 10:
            flash('No tienes suficientes lavadas para redimir. Necesitas al menos 10 lavadas.', 'error')
            return redirect(url_for('usuarios'))

        # Usar directamente el ID 3 para "lavada gratis" como confirmaste
        tipo_lavada_gratis_id = 3

        # Crear código único para la placa temporal
        timestamp = datetime.now().strftime('%Y%m%d%H%M%S')
        placa_temporal = f"GRATIS-{usuario_id}-{timestamp}"

        # Crear una nueva entrada en motocicletas con estado 'en espera'
        cursor.execute("""
            INSERT INTO motocicletas (placa, marca, modelo, nombre_cliente, telefono_cliente, tipo_lavada_id, usuario_id, estado, fecha_ingreso)
            VALUES (%s, %s, %s, %s, %s, %s, %s, 'en espera', %s)
        """, (
            placa_temporal,
            "LAVADA GRATIS",
            "REDIMIDA",
            usuario['nombre'],
            usuario['telefono'],
            tipo_lavada_gratis_id,
            usuario_id,
            datetime.now()
        ))

        # Reiniciar el contador de lavadas (restar 10)
        cursor.execute("""
            UPDATE usuarios
            SET total_lavadas = total_lavadas - 10,
                lavadas_gratis = lavadas_gratis + 1
            WHERE id = %s
        """, (usuario_id,))

        conn.commit()
        flash(f'¡Lavada gratis redimida exitosamente para {usuario["nombre"]}! La motocicleta aparecerá en "Proceso de Lavado".', 'success')

    except mysql.connector.Error as e:
        if conn:
            conn.rollback()
        flash(f'Error de base de datos: {str(e)}', 'error')
        print(f"Database error: {e}")  # Para debug en consola
        
    except Exception as e:
        if conn:
            conn.rollback()
        flash(f'Ocurrió un error inesperado: {str(e)}', 'error')
        print(f"Unexpected error: {e}")  # Para debug en consola
        
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()

    return redirect(url_for('usuarios'))


if __name__ == '__main__':
    app.run(debug=True)
